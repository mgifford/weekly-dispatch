# The Weekly Dispatch — common tasks
# Usage: make doctor | make audition | make serve | make test | make pilot

PY := .venv/bin/python
DISPATCH := ./bin/dispatch
EPISODE := episodes/2026-11-26
WINDOW_END ?= 2026-11-26
DAYS ?= 7

.PHONY: help bootstrap doctor audition compare serve test test-browser pilot draft audio preview final clean

help:
	@echo "doctor       check hardware, deps, models and configuration"
	@echo "bootstrap    create the local Python environment"
	@echo "audition     generate the short Kokoro audition"
	@echo "compare      generate a blind Kokoro + Edge comparison"
	@echo "serve        start the local audition/dashboard server"
	@echo "test         unit tests (no network/models/paid APIs)"
	@echo "test-browser Playwright + axe accessibility tests"
	@echo "draft        build evidence, story candidates and an episode draft"
	@echo "audio        synthesise, master and caption the pilot"
	@echo "preview      render the 720p preview"
	@echo "final        render 1080p captioned and clean versions"
	@echo "clean        remove speech caches only (never evidence or masters)"

bootstrap:
	./bootstrap.sh

doctor:
	$(DISPATCH) doctor

audition:
	$(DISPATCH) audition generate --script short --provider kokoro

compare:
	$(DISPATCH) audition compare --script short --providers kokoro,edge

serve:
	$(DISPATCH) audition serve

test:
	$(PY) -m pytest

test-browser:
	$(PY) -m pytest -m browser

draft:
	$(DISPATCH) data fetch --days 14
	$(DISPATCH) stories generate --end $(WINDOW_END) --days $(DAYS)
	$(DISPATCH) episode draft --end $(WINDOW_END) --days $(DAYS)
	$(DISPATCH) episode validate $(EPISODE)

audio:
	$(DISPATCH) audio generate $(EPISODE)
	$(DISPATCH) storyboard generate $(EPISODE)

preview:
	$(DISPATCH) render preview $(EPISODE)

final:
	$(DISPATCH) render final $(EPISODE)
	$(DISPATCH) render final $(EPISODE) --clean

clean:
	$(DISPATCH) clean
