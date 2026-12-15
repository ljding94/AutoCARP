"""Stop an entire cohort on an unavailable model service; never hide attempts."""
import json
import urllib.error
import urllib.request


class ModelUnavailable(RuntimeError):pass


def check(endpoint):
    try:
        with urllib.request.urlopen(endpoint.rstrip('/')+'/models',timeout=3) as response:
            value=json.load(response)
        if not any(m.get('id')=='ergo' for m in value.get('data',[])):
            raise ModelUnavailable('Local endpoint does not advertise the configured ergo model')
    except (OSError,ValueError,urllib.error.URLError) as error:
        raise ModelUnavailable(f'Local Ergo unavailable: {error}') from error
