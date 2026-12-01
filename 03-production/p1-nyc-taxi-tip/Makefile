# Comandi del progetto. Ambiente con ENV=dev (default) o ENV=prod.
#   make help

ENV     ?= dev
PY      ?= .venv-deploy/bin/python
# Una cartella .terraform per ambiente: impossibile applicare per errore a quello sbagliato
TF      := TF_DATA_DIR=.terraform-$(ENV) terraform -chdir=terraform
TFVARS  := -var-file=envs/$(ENV).tfvars.json
# Test con le stesse versioni del container SageMaker sklearn 1.4-2
TEST_ENV := uv run --no-project --python 3.10 --with "scikit-learn==1.4.2" --with "numpy==2.1.*" \
            --with "pandas==2.2.3" --with "pyarrow>=16" --with joblib --with boto3 --with pytest

export SAGEMAKER_SUPPRESS_V2_WARNING := 1

.PHONY: help venv test build init plan apply mirror-image train models approve deploy-model invoke load-test destroy

help: ## Elenco dei comandi
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-14s %s\n", $$1, $$2}'

venv: ## Crea .venv-deploy con SageMaker SDK, boto3, locust
	uv venv -p 3.12 .venv-deploy
	uv pip install -p .venv-deploy -r requirements-deploy.txt

test: ## Test locali (codice Python + piano Terraform simulato), nessuna risorsa AWS
	$(TEST_ENV) pytest -q -W "ignore::RuntimeWarning" tests
	$(PY) pipeline/build_pipeline.py --env dev --account-id 123456789012
	$(PY) pipeline/build_pipeline.py --env prod --account-id 123456789012
	TF_DATA_DIR=.terraform-test terraform -chdir=terraform init -backend=false -input=false >/dev/null
	TF_DATA_DIR=.terraform-test terraform -chdir=terraform test -var-file=envs/dev.tfvars.json
	@echo "ATTENZIONE: build/ ora contiene definizioni con un account finto: 'make apply' le rigenera."

build: ## Genera definizioni delle pipeline e pacchetto del codice in build/$(ENV)
	$(PY) pipeline/build_pipeline.py --env $(ENV)

init: ## Inizializza Terraform con lo state remoto dell'ambiente
	$(TF) init -backend-config=envs/$(ENV).backend.hcl

plan: build ## Mostra cosa cambierebbe
	$(TF) plan $(TFVARS)

apply: build ## Crea/aggiorna l'infrastruttura (chiede conferma)
	$(TF) apply $(TFVARS)

mirror-image: ## Copia l'immagine sklearn di AWS nel nostro ECR (Docker avviato; dopo il primo apply)
	$(PY) scripts/mirror_image.py --env $(ENV)

train: ## Avvia la pipeline di training e ne segue l'avanzamento
	$(PY) scripts/run_pipeline.py --env $(ENV)

models: ## Versioni nel Model Registry (stato, RMSE, quale è in servizio)
	$(PY) scripts/model_registry.py list --env $(ENV)

approve: ## Approva una versione: make approve ENV=prod VERSION=3
	$(PY) scripts/model_registry.py approve --env $(ENV) $(VERSION)

deploy-model: ## Mette in servizio una versione (anche per il rollback): make deploy-model VERSION=3
	$(PY) scripts/model_registry.py deploy --env $(ENV) $(VERSION)
	$(MAKE) apply ENV=$(ENV)

invoke: ## Smoke test dell'API (200 / 400 / 403)
	$(PY) scripts/invoke_api.py --url "$$($(TF) output -raw api_url)" --api-key "$$($(TF) output -raw api_key)"

load-test: ## 50 richieste/s per 5 minuti + confronto con gli SLO
	$(PY) scripts/load_test.py --env $(ENV) \
		--url "$$($(TF) output -raw api_url)" \
		--api-key "$$($(TF) output -raw api_key)" \
		--api-name "$$($(TF) output -raw api_name)"

destroy: build ## Cancella tutto l'ambiente (endpoint → versioni del registry → resto)
	$(TF) destroy $(TFVARS) -target=module.serving
	$(PY) scripts/model_registry.py purge --env $(ENV) --yes
	$(TF) destroy $(TFVARS)
