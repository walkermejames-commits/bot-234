import os, sys, tempfile, threading, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from one.ledger import Ledger, LedgerError, State

class ContentionTest(unittest.TestCase):
    def test_two_connection_claim_exactly_one_winner(self):
        with tempfile.TemporaryDirectory() as d:
            path=os.path.join(d,"one.db")
            a=Ledger(path, owner_token="t"); item=a.create_item("Contested",actor="james"); a.close()
            results=[]
            def claim(name):
                led=Ledger(path, owner_token="t")
                try: led.claim(item.id, actor=name); results.append((name,"won"))
                except LedgerError: results.append((name,"lost"))
                led.close()
            ts=[threading.Thread(target=claim,args=(n,)) for n in ("three","four")]
            [t.start() for t in ts]; [t.join() for t in ts]
            self.assertEqual(sorted(r[1] for r in results),["lost","won"])
    def test_receipts_consistent_after_restart(self):
        with tempfile.TemporaryDirectory() as d:
            path=os.path.join(d,"one.db")
            led=Ledger(path, owner_token="t")
            item=led.create_item("Durable",actor="james",idempotency_key="k1")
            led.claim(item.id,actor="three")
            led.transition(item.id,State.NEEDS_OWNER_APPROVAL,actor="three",evidence_ref="ev://1")
            before=[(r.actor,r.action,r.evidence_ref) for r in led.receipts(item.id)]
            led.close()
            led=Ledger(path, owner_token="t")
            after=[(r.actor,r.action,r.evidence_ref) for r in led.receipts(item.id)]
            self.assertEqual(before,after)
            done=led.transition(item.id,State.DONE,actor="james",evidence_ref="ev://1",owner_token="t")
            self.assertEqual(done.state,State.DONE); led.close()
    def test_clean_recovery_replay_after_restart(self):
        with tempfile.TemporaryDirectory() as d:
            path=os.path.join(d,"one.db")
            led=Ledger(path, owner_token="t")
            item=led.create_item("Recover",actor="james",idempotency_key="k2"); led.close()
            led=Ledger(path, owner_token="t")
            again=led.create_item("Recover",actor="james",idempotency_key="k2")
            self.assertEqual(again.id,item.id); self.assertEqual(len(led.list_items()),1)
            led.close()
if __name__=="__main__": unittest.main()
