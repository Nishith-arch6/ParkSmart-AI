.PHONY: install dev data train frontend-install frontend-build run run-legacy test cov lint format docker-build docker-run

install:
	pip install -r requirements.txt

dev:
	pip install -r requirements-dev.txt

data:
	python data/generate_data.py

train:
	python scripts/train_model.py

frontend-install:
	cd frontend && npm install

frontend-build:
	cd frontend && npm run build

run:
	python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --ws websockets-sansio

run-legacy:
	streamlit run app.py

test:
	python -m pytest tests/test_agent.py tests/test_alternative.py tests/test_auth_and_bookings.py tests/test_availability.py tests/test_backend_api.py tests/test_bengaluru_discovery.py tests/test_database.py tests/test_recommendation.py tests/test_reservations.py
	python -c "import sklearn, pytest; raise SystemExit(pytest.main(['tests/test_prediction.py', '-v']))"

cov:
	python -m pytest --cov=modules --cov=backend --cov-report=term-missing

lint:
	python -m ruff check backend modules scripts data tests
	python -m black --check backend modules scripts data tests
	python -m mypy backend modules scripts data

format:
	python -m black backend modules scripts data tests
	python -m ruff check --fix backend modules scripts data tests

docker-build:
	docker build -t parksmart-ai .

docker-run:
	docker run -p 8000:8000 parksmart-ai
