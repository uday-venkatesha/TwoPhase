.DEFAULT_GOAL := check
.PHONY: api dev api-smoke
api dev api-smoke:
	$(MAKE) -C relay $@
.PHONY: setup up down check migrate seed test-all model-setup index-policies search-setup mcp inspector

setup up down check migrate seed test-all model-setup index-policies search-setup mcp inspector:
	$(MAKE) -C relay $@

.PHONY: observability-setup observability-up observability-down observability-check
observability-setup observability-up observability-down observability-check:
	$(MAKE) -C relay $@

.PHONY: eval attack
eval attack:
	$(MAKE) -C relay $@
