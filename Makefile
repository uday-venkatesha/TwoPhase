.DEFAULT_GOAL := check
.PHONY: setup up down check migrate seed test-all model-setup index-policies search-setup mcp inspector

setup up down check migrate seed test-all model-setup index-policies search-setup mcp inspector:
	$(MAKE) -C relay $@
