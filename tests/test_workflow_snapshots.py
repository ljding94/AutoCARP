from pathlib import Path
import tempfile
import unittest

from autocarp.science import ScienceError
from autocarp.workflow_storage import hashes,read_snapshot,write_json
from autocarp.workflows import _check,_plan_digest


class SnapshotInterchangeTests(unittest.TestCase):
    def test_both_saved_formats_keep_exact_hashes_and_reject_original_mutation(self):
        for envelope in (False,True):
            with self.subTest(envelope=envelope),tempfile.TemporaryDirectory() as temporary:
                root=Path(temporary);(root/'original').mkdir();raw=root/'original/raw.bin';raw.write_bytes(b'original bytes')
                files=hashes(root/'original');snapshot=root/'snapshot.json';write_json(snapshot,{'schema_version':1,'files':files} if envelope else files)
                before=snapshot.read_bytes();parsed,pointer=read_snapshot(snapshot);self.assertEqual(parsed,files);self.assertEqual(pointer,'/files' if envelope else '')
                workflow={'components':[]};workflow['plan_sha256']=_plan_digest(workflow);_check(root,workflow);self.assertEqual(snapshot.read_bytes(),before)
                raw.write_bytes(b'changed bytes')
                with self.assertRaisesRegex(ScienceError,'differs from the pre-replay snapshot'):_check(root,workflow)
                self.assertEqual(snapshot.read_bytes(),before)

    def test_malformed_unsupported_or_unsafe_snapshots_fail_closed(self):
        bad=[[],{'schema_version':2,'files':{}},{'files':{},'ignored':True},{'../raw.bin':'a'*64},{'/raw.bin':'a'*64},{'a//b':'a'*64},{'a\\b':'a'*64},{'raw.bin':'not a digest'},{'raw.bin':True}]
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/'snapshot.json'
            for payload in bad:
                with self.subTest(payload=payload):
                    write_json(path,payload)
                    with self.assertRaises(ScienceError):read_snapshot(path)
            path.write_text('{broken JSON')
            with self.assertRaises(ScienceError):read_snapshot(path)
