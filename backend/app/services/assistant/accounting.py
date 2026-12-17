"""Pure, bounded assistant price estimation; no provider or settings import."""
from decimal import Decimal, ROUND_CEILING

DEFAULT_SITE_ASSISTANT_MODEL = "gemini-3.5-flash-lite"

MODELS = {
    "gemini-3.5-flash-lite": (0.10, 0.40),
    "gemini-3-flash-preview": (0.15, 0.60),
    "gemini-3.1-flash-lite": (0.10, 0.40),
    "gemini-3.5-flash": (0.15, 0.60),
    "gemini-3.8-flash": (0.15, 0.60),
    "gemini-3.1-pro-preview": (1.25, 10.00),
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-2.5-pro": (1.25, 10.00),
    "gemini-2.0-flash": (0.10, 0.40),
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
