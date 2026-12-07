export PYTHONPATH := src
.PHONY: test eval gate serve sweep stress attacks db
test:    ; python -m unittest discover -s tests -v
eval:    ; python -m fde_agent.evals.run_evals
gate:    ; python -m fde_agent.evals.gate
serve:   ; python -m fde_agent.server
sweep:   ; python -m fde_agent.evals.threshold_sweep
stress:  ; python -m fde_agent.evals.stress
attacks: ; python -m fde_agent.evals.security_suite
db:      ; python scripts/build_legacy_db.py
