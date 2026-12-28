.PHONY: install test demo serve
install: ; bash scripts/install.sh
test:    ; . .venv/bin/activate && pytest -q
demo:    ; . .venv/bin/activate && naef demo
serve:   ; . .venv/bin/activate && naef serve-api
