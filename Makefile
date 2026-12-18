.DEFAULT_GOAL := check
.PHONY: setup up down check migrate seed test-all

setup up down check migrate seed test-all:
	$(MAKE) -C relay $@
