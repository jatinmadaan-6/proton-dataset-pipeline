"""Optional synthetic generation boundary. No provider is called by default."""
def generate_examples(records, config):
    if not config.get("enabled",False): return []
    raise RuntimeError("Synthetic generation is opt-in but no provider adapter is configured. Configure a reviewed provider adapter before enabling.")
