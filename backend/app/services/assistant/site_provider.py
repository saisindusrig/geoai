"""Nebius-only streaming transport. No fallback, retries, or model escalation."""
import asyncio
import json
from app.services.ai.strict_json import object_json
import hashlib
import codecs
import logging
import httpx

logger = logging.getLogger(__name__)
from app.services.ai.nebius_config import resolve
from app.services.assistant.accounting import MODELS, estimate_usd, reported_accounting

MAX_INPUT_BYTES = 900000
MAX_TOTAL_PAYLOAD_BYTES = 3_200_000
VISION_TOKENS_PER_IMAGE = 3200
MAX_OUTPUT = 24576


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
        raise ValueError('Unsupported Nebius model')
    effort = reasoning_effort if reasoning_effort in ('low', 'medium', 'high') else 'medium'
    is_kimi = model.startswith('moonshotai/')
    body = {'model':model,'messages':messages,'max_tokens':4096 if model=='zai-org/GLM-5.3-Flash' else MAX_OUTPUT,'stream':True,
            'stream_options':{'include_usage':True},'temperature':.25 if is_kimi else .1}
    if include_reasoning_options:
        # Kimi K3 and GLM-5.4 can degenerate into synonym/{comma} loops under positive frequency_penalty
        use_zero_penalties = is_kimi or model == 'zai-org/GLM-5.4'
        body.update(frequency_penalty=0.0 if use_zero_penalties else 0.2, presence_penalty=0.0 if use_zero_penalties else 0.1, reasoning_effort=effort)
    if tools:
        body.update(tools=tools,tool_choice='auto')
    encoded=json.dumps(body,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf-8')
    sanitized_messages, image_count = _strip_base64_images(messages)
    if image_count > 0:
        text_body = {**body, 'messages': sanitized_messages}
        text_encoded = json.dumps(text_body, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')
    else:
        text_encoded = encoded
    text_limit = 80000 if model=="zai-org/GLM-5.3-Flash" else MAX_INPUT_BYTES
    if len(text_encoded) > text_limit or len(encoded) > MAX_TOTAL_PAYLOAD_BYTES:
        raise ValueError('Context exceeds the bounded provider request size')
    return body,encoded


def reservation(messages, model, tools, reasoning_effort='medium'):
    body,encoded=request_body(messages,model,tools,reasoning_effort=reasoning_effort)
    # Byte-level tokenizer ceiling plus explicit chat/tool-format allowance.
    # Base64 image data URIs are priced via a realistic per-image vision-token allowance
    # instead of raw base64 byte length so HD 1600px drawings do not falsely trip token/USD quotas.
    sanitized_messages, image_count = _strip_base64_images(messages)
    if image_count > 0:
        text_body = {**body, 'messages': sanitized_messages}
        text_bytes = len(json.dumps(text_body, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8'))
    else:
        text_bytes = len(encoded)
    overhead=1024+64*len(messages)+256*len(tools)
    input_bound=text_bytes+overhead+(image_count*VISION_TOKENS_PER_IMAGE)
    return {'request_sha256':hashlib.sha256(encoded).hexdigest(),'input_bytes':len(encoded),
            'input_token_bound':input_bound,'output_token_cap':body['max_tokens'],
            'tokens':input_bound+body['max_tokens'],
            'reserved_usd':estimate_usd(model,input_bound,body['max_tokens']),
            'model':model,'input_usd_per_million':MODELS[model][0],'output_usd_per_million':MODELS[model][1],
            'state':'RESERVED','actual_charge':'UNKNOWN'}


async def sse_lines(response):
    decoder=codecs.getincrementaldecoder('utf-8')()
    buffer='';received=0
    async for chunk in response.aiter_bytes():
        received+=len(chunk)
        if received>4000000:raise ValueError('Nebius response exceeds size limit')
        buffer+=decoder.decode(chunk)
        while '\n' in buffer:
            line,buffer=buffer.split('\n',1)
            if len(line)>512000:raise ValueError('Nebius SSE line exceeds size limit')
            yield line.rstrip('\r')
        if len(buffer)>512000:raise ValueError('Nebius SSE line exceeds size limit')
    buffer+=decoder.decode(b'',final=True)
    if buffer:yield buffer.rstrip('\r')


async def _read_nebius_sse(response, model, calls, state):
    async for line in sse_lines(response):
        if not line.startswith('data:'):
            continue
        data = line[5:].strip()
        if data == '[DONE]':
            state['done'] = True
            break
        event = object_json(data)
        if event.get('model') is not None:
            if event['model'] != model:
                raise ProviderFailure('MODEL_MISMATCH', 'Nebius returned a different model. Inference blocked pending provider/accounting review.')
            state['returned_model'] = event['model']
        if event.get('usage'):
            state['usage'] = event['usage']
            yield {'type': 'usage', 'usage': state['usage'], 'actual_charge': 'UNKNOWN'}
        for choice in event.get('choices', []):
            if choice.get('index', 0) != 0:
                raise ValueError('Unexpected completion choice')
            delta = choice.get('delta') or {}
            reasoning = delta.get('reasoning_content')
            if reasoning and isinstance(reasoning, str):
                if not state['thinking_sent']:
                    state['thinking_sent'] = True
                    yield {'type': 'progress', 'text': 'Reviewing the request…'}
            content = delta.get('content')
            if content:
                if not isinstance(content, str):
                    raise ValueError('Invalid provider text')
                state['text'] += content
                if len(state['text']) > 48000:
                    raise ValueError('Response text limit reached')
                yield {'type': 'delta', 'text': content}
            for part in delta.get('tool_calls') or []:
                index = part['index']
                if not isinstance(index, int) or index < 0 or index > 11:
                    raise ValueError('Tool count limit exceeded')
                call = calls.setdefault(index, {'id': '', 'type': 'function', 'function': {'name': '', 'arguments': ''}})
                if part.get('type', 'function') != 'function':
                    raise ValueError('Unsupported tool type')
                call['id'] += part.get('id', '')
                call['function']['name'] += part.get('function', {}).get('name', '')
                call['function']['arguments'] += part.get('function', {}).get('arguments', '')
            if choice.get('finish_reason'):
                state['finish'] = choice['finish_reason']


async def stream(messages, model, tools, reasoning_effort='medium'):
    read_timeout = 180.0 if reasoning_effort == 'high' else 120.0
    timeout_budget = 240 if reasoning_effort == 'high' else 150
    config = resolve(model=model, timeout=read_timeout)
    if config.base_url != 'https://api.tokenfactory.nebius.com/v1' or not config.api_key:
        raise ValueError('Nebius backend credentials or official endpoint unavailable')
    _, encoded = request_body(messages, model, tools, reasoning_effort=reasoning_effort)
    calls = {}
    state = {'text': '', 'finish': None, 'usage': None, 'done': False, 'returned_model': None, 'thinking_sent': False}
    http_timeout = httpx.Timeout(connect=20.0, read=read_timeout, write=30.0, pool=20.0)
    done = False
    async with asyncio.timeout(timeout_budget):
        async with httpx.AsyncClient(timeout=http_timeout, follow_redirects=False) as client:
            for allow_reasoning in (True, False):
                _, req_bytes = (
                    (None, encoded)
                    if allow_reasoning
                    else request_body(messages, model, tools, reasoning_effort=reasoning_effort, include_reasoning_options=False)
                )
                async with client.stream('POST', config.url('chat/completions'), headers={**config.headers(), 'Content-Type': 'application/json'}, content=req_bytes) as response:
                    if response.status_code == 400 and allow_reasoning:
                        err_body = (await response.aread()).decode('utf-8', 'ignore')[:240]
                        logger.warning("Nebius request returned 400 with reasoning options (%s); retrying without reasoning options", err_body)
                        continue
                    if response.status_code != 200:
                        logger.warning("Nebius request failed status=%s", response.status_code)
                        raise ProviderFailure("PROVIDER_RATE_LIMITED" if response.status_code == 429 else "PROVIDER_UNAVAILABLE", "Inference unavailable. Retry manually.")
                    async for event in _read_nebius_sse(response, model, calls, state):
                        yield event
                    break
    done = state['done']
    returned_model = state['returned_model']
    finish = state['finish']
    text = state['text']
    usage = state['usage']
    if done and returned_model is None:
        raise ProviderFailure('MODEL_UNCONFIRMED','Nebius did not identify the returned model. Inference blocked pending provider/accounting review.')
    if done and finish == 'length' and text.strip() and not calls:
        text = text.rstrip() + '\n\n*(Response reached output token limit.)*'
        finish = 'stop'
    if not done or finish not in ('stop','tool_calls') or (not text.strip() and not calls):
        raise ValueError('Nebius response incomplete or empty. Retry manually.')
    ordered = [calls[i] for i in sorted(calls)]
    valid_tool_finish = finish == 'tool_calls' or (done and finish == 'stop')
    if (finish=='tool_calls' and not ordered) or (ordered and (not valid_tool_finish or any(not c['id'] or len(c['id'])>128 for c in ordered) or len({c['id'] for c in ordered})!=len(ordered))):
        raise ValueError('Invalid native tool response')
    yield {'type':'completion','message':{'role':'assistant','content':text or None,**({'tool_calls':ordered} if ordered else {})},'usage':usage,'returned_model':returned_model}
