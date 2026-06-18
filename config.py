import os
from dotenv import load_dotenv

load_dotenv()

basedir = os.path.abspath(os.path.dirname(__file__))

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY') or '-inseguro'
    SQLALCHEMY_DATABASE_URI = 'sqlite:///' + os.path.join(basedir, 'instance', 'database.db')
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Modalidades de transporte
    MODALIDADES = {
        'A': 'Aéreo',
        'M': 'Marítimo',
        'T': 'Terrestre',
        'F': 'Ferroviário'
    }

    # Incoterms
    INCOTERMS = ['FOB', 'CIF', 'EXW', 'FAS', 'FCA', 'CPT', 'CIP', 'DAP', 'DPU', 'DDP']

    # Condições de pagamento
    CONDICOES_PAGAMENTO = ['À vista', '30 dias', '60 dias', '90 dias', 'Outro']

    # Moedas
    MOEDAS = ['USD', 'EUR', 'BRL', 'GBP', 'JPY', 'CNY', 'CHF', 'ARS', 'CLP', 'MXN']