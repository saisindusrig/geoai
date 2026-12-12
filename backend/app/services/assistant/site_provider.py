"""Nebius-only streaming transport. No fallback, retries, or model escalation."""
import asyncio
import json
import hashlib
import codecs
import logging
import httpx

logger = logging.getLogger(__name__)
from app.services.ai.nebius_config import resolve
from app.services.assistant.accounting import MODELS, estimate_usd, reported_accounting

MAX_INPUT_BYTES = 900000
MAX_OUTPUT = 12288


class ProviderFailure(ValueError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def request_body(messages, model, tools, reasoning_effort='medium', *, include_reasoning_options=True):
    if model not in MODELS:
        raise ValueError('Unsupported Nebius model')
    effort = reasoning_effort if reasoning_effort in ('low', 'medium', 'high') else 'medium'
    body = {'model':model,'messages':messages,'max_tokens':MAX_OUTPUT,'stream':True,
            'stream_options':{'include_usage':True},'temperature':.1}
    if include_reasoning_options:
        body.update(frequency_penalty=0.35, presence_penalty=0.15, reasoning_effort=effort)
    if tools:
        body.update(tools=tools,tool_choice='auto')
    encoded=json.dumps(body,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf-8')
    if len(encoded)>MAX_INPUT_BYTES:
        raise ValueError('Context exceeds the bounded provider request size')
    return body,encoded


def reservation(messages, model, tools, reasoning_effort='medium'):
    body,encoded=request_body(messages,model,tools,reasoning_effort=reasoning_effort)
    # Byte-level tokenizer ceiling plus explicit chat/tool-format allowance.
    # Includes system, history, Unicode, schemas, tool arguments/results and output.
    # Provider tokenization/billing is external: contradictory usage fails closed.
    overhead=1024+64*len(messages)+256*len(tools)
    input_bound=len(encoded)+overhead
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


def _strip_images(messages):
    cleaned = []
    for m in messages:
        c = m.get('content')
        if isinstance(c, list):
            text_parts = [p.get('text', '') for p in c if isinstance(p, dict) and p.get('type') == 'text']
            cleaned.append({**m, 'content': '\n'.join(text_parts)})
        else:
            cleaned.append(m)
    return cleaned


async def _read_nebius_sse(response, model, calls, state):
    async for line in sse_lines(response):
        if not line.startswith('data:'):
            continue
        data = line[5:].strip()
        if data == '[DONE]':
            state['done'] = True
            break
        event = json.loads(data)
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
                    yield {'type': 'progress', 'text': 'Deeply analyzing site geometry & structural engineering…'}
                if len(state['thinking_text']) < 20000:
                    chunk = reasoning[:20000 - len(state['thinking_text'])]
                    state['thinking_text'] += chunk
                    yield {'type': 'thinking', 'text': chunk}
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
    has_images = any(isinstance(m.get('content'), list) for m in messages)
    _, encoded = request_body(messages, model, tools, reasoning_effort=reasoning_effort)
    calls = {}
    state = {'text': '', 'thinking_text': '', 'finish': None, 'usage': None, 'done': False, 'returned_model': None, 'thinking_sent': False}
    http_timeout = httpx.Timeout(connect=20.0, read=read_timeout, write=30.0, pool=20.0)
    async with asyncio.timeout(timeout_budget):
        async with httpx.AsyncClient(timeout=http_timeout, follow_redirects=False) as client:
            retry_compat = False
            async with client.stream('POST', config.url('chat/completions'), headers={**config.headers(), 'Content-Type': 'application/json'}, content=encoded) as response:
                if response.status_code in (400, 422):
                    retry_compat = True
                elif response.status_code != 200:
                    err_body = (await response.aread()).decode('utf-8', errors='replace')[:500]
                    logger.warning('Nebius chat/completions failed: status=%s model=%s body=%s', response.status_code, model, err_body)
                    raise ProviderFailure('PROVIDER_RATE_LIMITED' if response.status_code == 429 else 'PROVIDER_UNAVAILABLE', 'Nebius quota reached. Retry manually later.' if response.status_code == 429 else 'Nebius inference unavailable. Retry manually.')
                else:
                    async for ev in _read_nebius_sse(response, model, calls, state):
                        yield ev
            if retry_compat:
                cleaned_msgs = _strip_images(messages) if has_images else messages
                _, compat_encoded = request_body(cleaned_msgs, model, tools, reasoning_effort=reasoning_effort, include_reasoning_options=False)
                async with client.stream('POST', config.url('chat/completions'), headers={**config.headers(), 'Content-Type': 'application/json'}, content=compat_encoded) as resp2:
                    if resp2.status_code != 200:
                        err_body2 = (await resp2.aread()).decode('utf-8', errors='replace')[:500]
                        logger.warning('Nebius compat retry failed: status=%s model=%s body=%s', resp2.status_code, model, err_body2)
                        raise ProviderFailure('PROVIDER_RATE_LIMITED' if resp2.status_code == 429 else 'PROVIDER_UNAVAILABLE', 'Nebius quota reached. Retry manually later.' if resp2.status_code == 429 else 'Nebius inference unavailable. Retry manually.')
                    async for ev in _read_nebius_sse(resp2, model, calls, state):
                        yield ev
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
    if (finish=='tool_calls' and not ordered) or (ordered and (finish!='tool_calls' or any(not c['id'] or len(c['id'])>128 for c in ordered) or len({c['id'] for c in ordered})!=len(ordered))):
        raise ValueError('Invalid native tool response')
    yield {'type':'completion','message':{'role':'assistant','content':text or None,**({'tool_calls':ordered} if ordered else {})},'usage':usage,'returned_model':returned_model}
