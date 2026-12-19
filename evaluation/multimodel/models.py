"""Explicit local-model selection. Never infer a cloud fallback or copy auth across hosts."""
import ipaddress
import json
from pathlib import Path
import urllib.request
from urllib.parse import urlsplit


class ModelUnavailable(RuntimeError):pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise ModelUnavailable('Local model redirects are refused')


def local_endpoint(value):
    u=urlsplit(value)
    if u.scheme not in ('http','https') or u.username or u.password or u.query or u.fragment:raise ValueError('Expected a credential-free local model base URL')
    if not u.hostname:raise ValueError('Missing model host')
    if u.hostname!='localhost':
        try:address=ipaddress.ip_address(u.hostname)
        except ValueError as error:raise ValueError('Use a pinned private IP or localhost for local model routing') from error
        if not (address.is_private or address.is_loopback) or address.is_unspecified or address.is_multicast:raise ValueError('Only local/private model endpoints are permitted')
    if not u.path.rstrip('/').endswith('/v1'):raise ValueError('Expected an explicit OpenAI-compatible /v1 base URL')
    return value.rstrip('/')


def selection(spec):
    value=spec.get('model_selection')
    if not isinstance(value,dict) or set(value)-{'provider','id','endpoint','label','weights_attested'} or not all(isinstance(value.get(k),str) and value[k] for k in ('provider','id','endpoint')):raise ValueError('Explicit model_selection provider/id/endpoint required')
    endpoint=local_endpoint(value['endpoint']);config=json.loads(Path(spec['pi']['models']).read_text())
    provider=config['providers'][value['provider']]
    if local_endpoint(provider['baseUrl'])!=endpoint:raise ValueError('Model selection and private host configuration disagree')
    if not any(m.get('id')==value['id'] for m in provider.get('models',[])):raise ValueError('Selected model missing from Pi configuration')
    return {**value,'endpoint':endpoint,'qualified_id':value['provider']+'/'+value['id']}


def check_model(endpoint,model):
    url=local_endpoint(endpoint)+'/models'
    try:
        opener=urllib.request.build_opener(NoRedirect)
        with opener.open(url,timeout=5) as f:data=json.loads(f.read(2_000_000))
        if not any(m.get('id')==model for m in data.get('data',[])):raise ModelUnavailable('The selected local model is not advertised')
    except (OSError,ValueError) as error:raise ModelUnavailable('Configured local model is unavailable') from error


def replace_model_argument(command,qualified_id):
    result=list(command)
    try:i=result.index('--model')
    except ValueError as error:raise ValueError('Host launch is missing explicit model selection') from error
    if i+1>=len(result) or result[i+1]!='ergo-local/ergo':raise ValueError('Unexpected legacy host model selection')
    result[i+1]=qualified_id
    return result


def host_command(spec,case,task,arm):
    from evaluation.ca09.benchmark import command_for
    chosen=selection(spec)
    workspace,command,env=command_for(spec,case,task,'pi','native' if arm=='native' else 'autocarp')
    return workspace,replace_model_argument(command,chosen['qualified_id']),env
