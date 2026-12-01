# Project-specific make targets (the kit Makefile includes this file).

STUDIO_PORT ?= 4177
STUDIO_PY   ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)

.PHONY: studio studio-stop

# One command to (re)start Studio: frees the port if an old server still holds it, then serves in the foreground.
# Ctrl-C stops it. `make studio STUDIO_PORT=4200` uses another port.
studio:
	@$(MAKE) --no-print-directory studio-stop
	@echo "Studio: http://127.0.0.1:$(STUDIO_PORT)  (Ctrl-C stops; run 'make studio' again to restart)"
	@exec $(STUDIO_PY) -m studio.server --port $(STUDIO_PORT)

studio-stop:
	@pids=$$(lsof -tiTCP:$(STUDIO_PORT) -sTCP:LISTEN 2>/dev/null); \
	if [ -n "$$pids" ]; then echo "Stopping old Studio on port $(STUDIO_PORT) (pid $$pids)"; kill $$pids; \
	  for i in 1 2 3 4 5 6 7 8 9 10; do lsof -tiTCP:$(STUDIO_PORT) -sTCP:LISTEN >/dev/null 2>&1 || break; sleep 0.3; done; fi
