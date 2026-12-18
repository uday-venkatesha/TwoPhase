.DEFAULT_GOAL := check
.PHONY: setup up down check

setup up down check:
	$(MAKE) -C relay $@
