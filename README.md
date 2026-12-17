# Guild Web Browser

**[PT-BR]** Um navegador web minimalista para Linux.

## Requisitos

- Linux com Python 3.10 ou superior;
- Bibliotecas do sistema usadas pelo Qt WebEngine.

## Como executar

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements-dev.txt

python main.py # abre em uma página em branco
python main.py https://exemplo.com # abre em um endereço
```

## Testes

```bash
python -m pytest
```
