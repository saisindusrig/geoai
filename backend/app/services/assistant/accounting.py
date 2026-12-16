"""Pure, bounded assistant price estimation; no provider or settings import."""
from decimal import Decimal, ROUND_CEILING

DEFAULT_SITE_ASSISTANT_MODEL = "moonshotai/Kimi-K3.1-Pro"

MODELS = {
    DEFAULT_SITE_ASSISTANT_MODEL: (2.00, 10.00),
    'zai-org/GLM-5.3-Flash': (0.15, 0.50),
    'zai-org/GLM-5.4': (1.40, 4.40),
    'zai-org/GLM-5.3': (1.40, 4.40),
    'zai-org/GLM-5.2': (1.20, 4.00),
    'deepseek-ai/DeepSeek-V4-Pro-0813': (1.40, 4.40),
    'deepseek-ai/DeepSeek-V4.1-Flash-1017': (0.30, 1.00),
    'deepseek-ai/DeepSeek-V4.1-Flash-1017-fast': (0.20, 0.70),
    'moonshotai/Kimi-K3': (1.00, 3.50),
    'nvidia/Nemotron-3.5-Super-VL': (0.80, 2.50),
    'nvidia/Nemotron-3-Ultra-550b-a55b': (1.40, 4.40),
    'nvidia/nemotron-3-super-120b-a12b': (0.60, 2.00),
    'nvidia/Nemotron-3_5-Lightning': (0.25, 0.90),
    'nvidia/NVIDIA-Nemotron-3-Nano-30B-A3B': (0.15, 0.50),
    'openai/gpt-oss-120b': (0.50, 1.80),
    'NousResearch/Hermes-4-405B': (1.20, 3.80),
    'MiniMaxAI/MiniMax-M3': (0.80, 2.80),
    'Qwen/Qwen3.8-27B': (0.25, 0.90),
    'Qwen/Qwen3-30B-A3B-Instruct-2507': (0.25, 0.90),
    'google/gemma-3-27b-it': (0.25, 0.90),
    'meta-models/muse-spark-open': (0.50, 1.50),
    'reflection/beam': (0.50, 1.50),
    'thinkingmachines/Inkling-2-Small': (0.25, 0.90),
}


def estimate_usd(model, prompt, output):
    return estimate_at_rates(MODELS[model], prompt, output)


def estimate_at_rates(prices, prompt, output):
    value=(Decimal(prompt)*Decimal(str(prices[0]))+Decimal(output)*Decimal(str(prices[1])))/Decimal(1000000)
    return float(value.quantize(Decimal('0.000000000001'),rounding=ROUND_CEILING))


def reported_accounting(quote, usage):
    if not isinstance(usage,dict):
        return None
    prompt=usage.get('prompt_tokens');output=usage.get('completion_tokens')
    if any(type(v) is not int or v<0 for v in (prompt,output)) or prompt==0:
        return None
    if 'total_tokens' in usage and (type(usage['total_tokens']) is not int or usage['total_tokens']!=prompt+output):
        return None
    reasoning=(usage.get('completion_tokens_details') or {}).get('reasoning_tokens') if isinstance(usage.get('completion_tokens_details') or {},dict) else None
    if reasoning is not None and (type(reasoning) is not int or reasoning<0 or reasoning>output):
        return None
    if quote.get("provider") in ("anthropic", "openai"):
        price = estimate_at_rates((quote["input_usd_per_million"], quote["output_usd_per_million"]), prompt, output)
    else:
        price = estimate_usd(quote["model"],prompt,output)
    return {'tokens':prompt+output,'estimated_usd':price,
            'within_bound':prompt<=quote['input_token_bound'] and output<=quote['output_token_cap']}
