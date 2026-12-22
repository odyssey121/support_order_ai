.PHONY: test-chat test-chat-smoke

CUSTOMER_ID ?= 1
CASES ?=
REPORT := support_chat_results_$(shell date +%Y%m%d_%H%M%S).json

test-chat:
	mkdir -p evals/results
	docker compose exec -T api python /app/evals/test_support_chat.py \
		--customer-id $(CUSTOMER_ID) \
		$(if $(CASES),--case $(CASES)) \
		--output /app/evals/results/$(REPORT)

test-chat-smoke:
	$(MAKE) test-chat CASES="2 3 7 9 11"