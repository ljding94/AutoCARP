import json
from pathlib import Path
import tempfile
import unittest
from evaluation.multimodel.models import local_endpoint,selection,replace_model_argument

class LocalModelTests(unittest.TestCase):
    def test_public_or_credential_bearing_endpoints_refused(self):
        for endpoint in ('https://api.openai.com/v1','https://8.8.8.8/v1','http://key@10.0.0.1/v1','http://0.0.0.0/v1','http://224.0.0.1/v1','http://localhost/v1?key=x','http://localhost'):
            with self.assertRaises(ValueError):local_endpoint(endpoint)
        self.assertEqual(local_endpoint('http://10.0.0.1:8000/v1/'),'http://10.0.0.1:8000/v1')
    def test_selected_model_and_config_must_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'models.json';p.write_text(json.dumps({'providers':{'local':{'baseUrl':'http://10.0.0.1:8000/v1','models':[{'id':'gemma-4-31b-it-nvfp4'}]}}}))
            s={'pi':{'models':str(p)},'model_selection':{'provider':'local','id':'gemma-4-31b-it-nvfp4','endpoint':'http://10.0.0.1:8000/v1'}}
            self.assertEqual(selection(s)['qualified_id'],'local/gemma-4-31b-it-nvfp4')
            s['model_selection']['id']='ergo'
            with self.assertRaises(ValueError):selection(s)
            s['model_selection']['endpoint']='http://10.0.0.2/v1'
            with self.assertRaises(ValueError):selection(s)
    def test_same_explicit_replacement_for_all_arms_no_prompt_mutation(self):
        c=['sandbox','pi','--model','ergo-local/ergo','--print','read task.md'];v=replace_model_argument(c,'local/gemma')
        self.assertEqual(c[3],'ergo-local/ergo');self.assertEqual(v[3],'local/gemma');self.assertEqual(v[-1],c[-1])
        with self.assertRaises(ValueError):replace_model_argument(['pi'],'local/ergo')

    def test_primary_and_comparison_profiles(self):
        from evaluation.multimodel.models import development_profiles
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / 'models.json'
            endpoint = 'http://localhost:8000/v1'
            ids = ['gemma-4-31b-it-nvfp4', 'mistral-5-flash', 'ergo']
            config.write_text(json.dumps({'providers': {'test': {
                'baseUrl': endpoint, 'models': [{'id': m} for m in ids]}}}))
            profiles = [dict(key=k, config=str(config),
                             selection=dict(provider='test', id=m, endpoint=endpoint))
                        for k, m in zip(('gemma31b', 'mistral5flash'), ids)]
            self.assertEqual(development_profiles(profiles), profiles[::-1])
            with self.assertRaises(ValueError):
                development_profiles([profiles[0], profiles[0]])
            profiles[1]['selection']['id'] = 'ergo'
            with self.assertRaises(ValueError):
                development_profiles(profiles)
            profiles[1]['key'] = 'ergo'
            with self.assertRaises(ValueError):
                development_profiles(profiles)
