"""One uncached lookup using the application's quota and credential handling."""
import asyncio
import logging
import re


def main():
    logging.disable(logging.CRITICAL)
    try:
        from app.services.geospatial import geocoding

        config = geocoding.settings
        if not config.GOOGLE_MAPS_GEOCODE_ENABLED or not config.effective_google_maps_server_api_key:
            print("GOOGLE_GEOCODING_DISABLED_OR_MISSING_KEY")
            return 1
        config.GOOGLE_MAPS_CACHE_TTL_SECONDS = 0
        results, cached, _ = asyncio.run(geocoding._google_geocode("Pune Junction, Maharashtra, India"))
        print("Google results:", len(results), "Cached:", cached)
        return 0 if results and not cached else 1
    except Exception as error:
        code = str(error)
        if not re.fullmatch(r"google_http_[0-9]{3}(?:_[a-z_]+)?|quota_exceeded|quota_service_unavailable", code):
            code = type(error).__name__
        print("Diagnostic:", code)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
