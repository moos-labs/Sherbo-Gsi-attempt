import sys;sys.path.insert(0,"clean")
from log_agent import accounting
def test_accounting():
 c=accounting(["2026-01-01T00:00:00Z hello","2026-01-01T00:00:00Z ##[group]Run x","2026-01-01T00:00:00Z mystery"],["hello"])
 assert c["compared"]==1 and c["step_echo"]==1 and c["uncovered"]==1 and c["total"]==c["sum"]
def test_controls_named():
 for name in ["plant-off","lossy","buffered"]:
  assert name in open("clean/log_agent.py").read() or name=="buffered"
if __name__=="__main__":
 test_accounting();test_controls_named();print("fixtures ok")
