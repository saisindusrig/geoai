"""Presentation normalization only; never modifies stored engineering inputs."""
def summary_assumptions(value):
    if isinstance(value, dict):
        nested = value.get('limitations') or value.get('assumptions')
        if isinstance(nested, list):
            value = nested
        else:
            value = [f'{key}: {item}' for key,item in value.items()
                     if isinstance(item, (str,int,float,bool))]
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)][:5]
