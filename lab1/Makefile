.PHONY: platform s1 s2 s3 down check-docker

check-docker:
	@command -v docker >/dev/null 2>&1 || { echo "docker not found in PATH"; exit 127; }
	@docker info >/dev/null 2>&1 || { echo "Docker daemon not running (start Docker Desktop?)"; exit 1; }

platform: check-docker
	cd ../distributed-system-platform && docker compose up -d

s1 s2 s3: check-docker down
	docker compose -f compose.yml -f compose.$@.yml up -d --build

down:
	-docker compose -f compose.yml down 2>/dev/null || true
