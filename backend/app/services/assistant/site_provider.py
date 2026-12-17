"""Google AI Studio (Gemini) streaming transport. No fallback, retries, or model escalation."""
import asyncio
import codecs
import hashlib
import json
import logging
import httpx

logger = logging.getLogger(__name__)
from app.services.ai import gemini
from app.services.ai.gemini_config import DEFAULT_BASE_URL, resolve
from app.services.ai.strict_json import object_json
from app.services.assistant.accounting import MODELS, estimate_usd, reported_accounting

MAX_INPUT_BYTES = 900000
MAX_TOTAL_PAYLOAD_BYTES = 3_200_000
VISION_TOKENS_PER_IMAGE = 3200
MAX_OUTPUT = 24576
FLASH_MAX_OUTPUT = 8192
FLASH_DEEP_MAX_OUTPUT = 16384
FLASH_TEXT_LIMIT_BYTES = 600_000
MAX_THINKING_STREAM_CHARS = 6000


class ProviderFailure(ValueError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def _strip_base64_images(messages):
    """Return (sanitized_messages, image_count) with data:image base64 URLs replaced by a compact token."""
    sanitized = []
    image_count = 0
    for msg in messages:
        if not isinstance(msg, dict) or not isinstance(msg.get('content'), list):
            sanitized.append(msg)
            continue
        new_parts = []
        changed = False
        for part in msg['content']:
            if (
                isinstance(part, dict)
                and part.get('type') == 'image_url'
                and isinstance(part.get('image_url'), dict)
                and isinstance(part['image_url'].get('url'), str)
                and part['image_url']['url'].startswith('data:image/')
            ):
                image_count += 1
                changed = True
                new_parts.append({'type': 'image_url', 'image_url': {'url': '<image_omitted>'}})
            else:
                new_parts.append(part)
        sanitized.append({**msg, 'content': new_parts} if changed else msg)
    return sanitized, image_count


def request_body(messages, model, tools, reasoning_effort='medium', *, include_reasoning_options=True):
    if model not in MODELS:
        raise ValueError('Unsupported Gemini model')
    effort = reasoning_effort if reasoning_effort in ('low', 'medium', 'high') else 'medium'
    is_flash_or_lite = ('flash' in model.lower() or 'lite' in model.lower())
    max_out = (FLASH_DEEP_MAX_OUTPUT if effort == 'high' else FLASH_MAX_OUTPUT) if is_flash_or_lite else MAX_OUTPUT
    system_instruction, contents = gemini.openai_messages_to_gemini(messages)
    gen_cfg = {
        'temperature': 0.1,
        'maxOutputTokens': max_out,
    }
    if include_reasoning_options and model.startswith(('gemini-2.5', 'gemini-3')):
        high_budget = 4096 if is_flash_or_lite else 8192
        budget = 1024 if effort == 'low' else high_budget if effort == 'high' else 2048
        gen_cfg['thinkingConfig'] = {'thinkingBudget': budget}
    body = {
        'contents': contents,
        'generationConfig': gen_cfg,
    }
    if system_instruction:
        body['systemInstruction'] = system_instruction
    gemini_tools = gemini.openai_tools_to_gemini(tools)
    if gemini_tools:
        body['tools'] = gemini_tools
        body['toolConfig'] = {'functionCallingConfig': {'mode': 'AUTO'}}
    encoded = json.dumps(body, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')
    sanitized_messages, image_count = _strip_base64_images(messages)
    if image_count > 0:
        sys_san, contents_san = gemini.openai_messages_to_gemini(sanitized_messages)
        text_body = {**body, 'contents': contents_san}
        if sys_san:
            text_body['systemInstruction'] = sys_san
        text_encoded = json.dumps(text_body, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')
    else:
        text_encoded = encoded
    if is_flash_or_lite:
        text_limit = FLASH_TEXT_LIMIT_BYTES if model.startswith('gemini-3') else 160000
    else:
        text_limit = MAX_INPUT_BYTES
    if len(text_encoded) > text_limit or len(encoded) > MAX_TOTAL_PAYLOAD_BYTES:
        raise ValueError('Context exceeds the bounded provider request size')
    return body, encoded


def reservation(messages, model, tools, reasoning_effort='medium'):
    body, encoded = request_body(messages, model, tools, reasoning_effort=reasoning_effort)
    sanitized_messages, image_count = _strip_base64_images(messages)
    if image_count > 0:
        sys_san, contents_san = gemini.openai_messages_to_gemini(sanitized_messages)
        text_body = {**body, 'contents': contents_san}
        if sys_san:
            text_body['systemInstruction'] = sys_san
        text_bytes = len(json.dumps(text_body, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8'))
    else:
        text_bytes = len(encoded)
    overhead = 1024 + 64 * len(messages) + 256 * len(tools)
    input_bound = text_bytes + overhead + (image_count * VISION_TOKENS_PER_IMAGE)
    max_out = body['generationConfig']['maxOutputTokens']
    return {
        'request_sha256': hashlib.sha256(encoded).hexdigest(),
        'input_bytes': len(encoded),
        'input_token_bound': input_bound,
        'output_token_cap': max_out,
        'tokens': input_bound + max_out,
        'reserved_usd': estimate_usd(model, input_bound, max_out),
        'model': model,
        'input_usd_per_million': MODELS[model][0],
        'output_usd_per_million': MODELS[model][1],
        'state': 'RESERVED',
        'actual_charge': 'UNKNOWN',
    }


async def sse_lines(response):
    decoder = codecs.getincrementaldecoder('utf-8')()
    buffer = ''
    received = 0
    async for chunk in response.aiter_bytes():
        received += len(chunk)
        if received > 4000000:
            raise ValueError('Gemini response exceeds size limit')
        buffer += decoder.decode(chunk)
        while '\n' in buffer:
            line, buffer = buffer.split('\n', 1)
            if len(line) > 512000:
                raise ValueError('Gemini SSE line exceeds size limit')
            yield line.rstrip('\r')
        if len(buffer) > 512000:
            raise ValueError('Gemini SSE line exceeds size limit')
    buffer += decoder.decode(b'', final=True)
    if buffer:
        yield buffer.rstrip('\r')


_SAME_TIER_FLASH_ALIASES = frozenset({
    ('gemini-3.5-flash', 'gemini-3.8-flash'),
    ('gemini-3.6-flash', 'gemini-3.8-flash'),
    ('gemini-3.7-flash', 'gemini-3.8-flash'),
})


def _model_matches(requested: str, returned: str) -> bool:
    clean_ret = returned[len('models/'):] if returned.startswith('models/') else returned
    clean_req = requested[len('models/'):] if requested.startswith('models/') else requested
    if clean_ret == clean_req or clean_ret.startswith(clean_req + '-'):
        return True
    if (clean_req, clean_ret) in _SAME_TIER_FLASH_ALIASES and MODELS.get(clean_req) == MODELS.get(clean_ret):
        return True
    return False


async def _read_gemini_sse(response, model, calls, state):
    async for line in sse_lines(response):
        if not line.startswith('data:'):
            continue
        data = line[5:].strip()
        if not data:
            continue
        if data == '[DONE]':
            state['done'] = True
            break
        event = object_json(data)
        returned_version = event.get('modelVersion')
        if returned_version is not None:
            if not isinstance(returned_version, str) or not _model_matches(model, returned_version):
                raise ProviderFailure('MODEL_MISMATCH', 'Gemini returned a different model. Inference blocked pending provider/accounting review.')
            state['returned_model'] = returned_version
        if isinstance(event.get('usageMetadata'), dict):
            # Gemini repeats cumulative, monotonically growing usageMetadata on SSE chunks.
            # Keep only the latest snapshot; the final completion event carries the settled usage.
            _, _, _, parsed_usage = gemini.extract_gemini_text_and_calls(event)
            if parsed_usage:
                state['usage'] = parsed_usage
        for cand in event.get('candidates', []):
            if cand.get('index', 0) != 0:
                raise ValueError('Unexpected completion candidate')
            content_obj = cand.get('content') or {}
            for part in content_obj.get('parts') or []:
                if not isinstance(part, dict):
                    continue
                if part.get('thought') and isinstance(part.get('text'), str) and part['text']:
                    if not state['thinking_sent']:
                        state['thinking_sent'] = True
                        yield {'type': 'progress', 'text': 'Reviewing the request…'}
                    remaining = MAX_THINKING_STREAM_CHARS - state.get('thinking_chars', 0)
                    if remaining > 0:
                        thought_chunk = part['text'][:remaining]
                        state['thinking_chars'] = state.get('thinking_chars', 0) + len(thought_chunk)
                        yield {'type': 'thinking', 'text': thought_chunk}
                elif isinstance(part.get('text'), str) and part['text']:
                    text_chunk = part['text']
                    state['text'] += text_chunk
                    if len(state['text']) > 48000:
                        raise ValueError('Response text limit reached')
                    yield {'type': 'delta', 'text': text_chunk}
                if isinstance(part.get('functionCall'), dict):
                    fc = part['functionCall']
                    idx = len(calls)
                    if idx > 11:
                        raise ValueError('Tool count limit exceeded')
                    call_entry = {
                        'id': f'call_{idx}',
                        'type': 'function',
                        'function': {
                            'name': str(fc.get('name') or ''),
                            'arguments': json.dumps(fc.get('args') if isinstance(fc.get('args'), dict) else {}, ensure_ascii=False, separators=(',', ':')),
                        },
                    }
                    if isinstance(part.get('thoughtSignature'), str) and part['thoughtSignature']:
                        call_entry['thoughtSignature'] = part['thoughtSignature']
                    calls[idx] = call_entry
            raw_finish = cand.get('finishReason')
            if raw_finish:
                finish_map = {'STOP': 'stop', 'MAX_TOKENS': 'length', 'SAFETY': 'content_filter', 'RECITATION': 'content_filter'}
                state['finish'] = finish_map.get(raw_finish, raw_finish.lower() if isinstance(raw_finish, str) else None)
                state['done'] = True


async def stream(messages, model, tools, reasoning_effort='medium'):
    read_timeout = 180.0 if reasoning_effort == 'high' else 120.0
    timeout_budget = 240 if reasoning_effort == 'high' else 150
    config = resolve(model=model, timeout=read_timeout)
    if config.base_url != DEFAULT_BASE_URL or not config.api_key:
        raise ValueError('Gemini backend credentials or official endpoint unavailable')
    _, encoded = request_body(messages, model, tools, reasoning_effort=reasoning_effort)
    calls = {}
    state = {'text': '', 'finish': None, 'usage': None, 'done': False, 'returned_model': None, 'thinking_sent': False, 'thinking_chars': 0}
    http_timeout = httpx.Timeout(connect=20.0, read=read_timeout, write=30.0, pool=20.0)
    async with asyncio.timeout(timeout_budget):
        async with httpx.AsyncClient(timeout=http_timeout, follow_redirects=False) as client:
            for allow_reasoning in (True, False):
                calls.clear()
                state.update({
                    'text': '',
                    'finish': None,
                    'usage': None,
                    'done': False,
                    'returned_model': None,
                    'thinking_sent': False,
                    'thinking_chars': 0,
                })
                _, req_bytes = (
                    (None, encoded)
                    if allow_reasoning
                    else request_body(messages, model, tools, reasoning_effort=reasoning_effort, include_reasoning_options=False)
                )
                retry_without_reasoning = False
                streamed_ok = False
                for transient_attempt in range(3):
                    async with client.stream(
                        'POST',
                        config.url(f'models/{config.model}:streamGenerateContent?alt=sse'),
                        headers={**config.headers(), 'Content-Type': 'application/json'},
                        content=req_bytes,
                    ) as response:
                        if response.status_code == 400 and allow_reasoning:
                            err_body = (await response.aread()).decode('utf-8', 'ignore')[:240]
                            logger.warning('Gemini request returned 400 with thinkingConfig (%s); retrying without thinkingConfig', err_body)
                            retry_without_reasoning = True
                            break
                        if response.status_code in (502, 503, 504) and transient_attempt < 2:
                            err_body = gemini.sanitized((await response.aread()).decode('utf-8', 'ignore'), max_length=200)
                            backoff_s = 1.0 * (transient_attempt + 1)
                            logger.warning(
                                'Gemini transient %s on %s (attempt %s/3: %s); retrying in %.1fs',
                                response.status_code,
                                config.model,
                                transient_attempt + 1,
                                err_body,
                                backoff_s,
                            )
                            await asyncio.sleep(backoff_s)
                            continue
                        if response.status_code != 200:
                            err_body = gemini.sanitized((await response.aread()).decode('utf-8', 'ignore'), max_length=240)
                            logger.warning('Gemini request failed status=%s model=%s detail=%s', response.status_code, config.model, err_body)
                            if response.status_code == 429:
                                raise ProviderFailure(
                                    'PROVIDER_RATE_LIMITED',
                                    f'Gemini rate limit reached on {config.model}. Wait a few seconds or switch models, then retry.',
                                )
                            if response.status_code == 404:
                                raise ProviderFailure(
                                    'PROVIDER_UNAVAILABLE',
                                    f'Selected Gemini model ({config.model}) is unavailable on this API key. Choose another model and retry.',
                                )
                            if response.status_code in (401, 403):
                                raise ProviderFailure(
                                    'PROVIDER_UNAVAILABLE',
                                    'Gemini API key was rejected or lacks permission on Google AI Studio. Check GEMINI_API_KEY configuration.',
                                )
                            if response.status_code in (500, 502, 503, 504):
                                raise ProviderFailure(
                                    'PROVIDER_UNAVAILABLE',
                                    f'Selected Gemini model ({config.model}) is temporarily overloaded ({response.status_code}). Retry or switch models.',
                                )
                            if response.status_code == 400:
                                raise ProviderFailure(
                                    'PROVIDER_UNAVAILABLE',
                                    f'Gemini rejected the request payload (400) on {config.model}. Switch models or retry.',
                                )
                            raise ProviderFailure('PROVIDER_UNAVAILABLE', 'Inference unavailable. Retry manually.')
                        async for event in _read_gemini_sse(response, model, calls, state):
                            yield event
                        streamed_ok = True
                        break
                if retry_without_reasoning:
                    continue
                if (
                    streamed_ok
                    and allow_reasoning
                    and state['done']
                    and state['finish'] in ('length', 'malformed_function_call', 'unexpected_tool_call')
                    and not state['text'].strip()
                    and not calls
                ):
                    logger.warning(
                        'Gemini thinking pass ended with finish=%s and empty output on %s; retrying without thinkingConfig',
                        state['finish'],
                        config.model,
                    )
                    continue
                break
    done = state['done']
    returned_model = state['returned_model']
    finish = state['finish']
    text = state['text']
    usage = state['usage']
    if done and returned_model is None:
        raise ProviderFailure('MODEL_UNCONFIRMED', 'Gemini did not identify the returned model. Inference blocked pending provider/accounting review.')
    if done and finish == 'length' and text.strip() and not calls:
        text = text.rstrip() + '\n\n*(Response reached output token limit.)*'
        finish = 'stop'
    if not done or finish not in ('stop', 'tool_calls') or (not text.strip() and not calls):
        raise ValueError('Gemini response incomplete or empty. Retry manually.')
    ordered = [calls[i] for i in sorted(calls)]
    valid_tool_finish = finish == 'tool_calls' or (done and finish == 'stop')
    if (finish == 'tool_calls' and not ordered) or (ordered and (not valid_tool_finish or any(not c['id'] or len(c['id']) > 128 for c in ordered) or len({c['id'] for c in ordered}) != len(ordered))):
        raise ValueError('Invalid native tool response')
    yield {
        'type': 'completion',
        'message': {'role': 'assistant', 'content': text or None, **({'tool_calls': ordered} if ordered else {})},
        'usage': usage,
        'returned_model': returned_model,
    }
