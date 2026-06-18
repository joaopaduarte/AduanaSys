from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from datetime import datetime

db = SQLAlchemy()

# Tabela de usuários (para login)
class Usuario(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    perfil = db.Column(db.String(20), nullable=False)  # 'admin' ou 'operador'
    nome_completo = db.Column(db.String(100))
    ativo = db.Column(db.Boolean, nullable=False, default=True)

    def get_id(self):
        return str(self.id)

    @property
    def is_active(self):
        return self.ativo

    def __repr__(self):
        return f'<Usuario {self.username}>'

# Exportador
class Exportador(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(100), nullable=False, unique=True)
    endereco = db.Column(db.String(200))
    cnpj = db.Column(db.String(18))
    contato = db.Column(db.String(100))
    telefone = db.Column(db.String(20))
    email = db.Column(db.String(100))

    processos = db.relationship('Processo', backref='exportador_ref', lazy=True)

    def __repr__(self):
        return f'<Exportador {self.nome}>'

# Produto (IPC como PK)
class Produto(db.Model):
    ipc = db.Column(db.String(20), primary_key=True)
    ncm = db.Column(db.String(20), nullable=False)
    descricao = db.Column(db.String(200), nullable=False)
    unidade_medida = db.Column(db.String(10))
    peso_padrao = db.Column(db.Float)

    itens = db.relationship('ItemProcesso', backref='produto_ref', lazy=True)

    def __repr__(self):
        return f'<Produto {self.ipc}>'

# Processo (desembaraço)
class Processo(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    numero = db.Column(db.String(20), unique=True, nullable=False)
    modalidade = db.Column(db.String(1), nullable=False)  # A, M, T, F
    exportador_id = db.Column(db.Integer, db.ForeignKey('exportador.id'), nullable=False)
    data_abertura = db.Column(db.DateTime, default=datetime.utcnow)
    eta_carga = db.Column(db.Date)
    local_embarque = db.Column(db.String(100))
    local_chegada = db.Column(db.String(100))
    moeda = db.Column(db.String(10))
    valor_total = db.Column(db.Float, default=0.0)
    incoterm = db.Column(db.String(10))
    condicao_pagamento = db.Column(db.String(50))
    vencimento = db.Column(db.Date)
    status = db.Column(db.String(20), nullable=False, default='em_andamento')

    # Relacionamentos
    itens = db.relationship('ItemProcesso', backref='processo', lazy=True, cascade="all, delete-orphan")
    documentos = db.relationship('Documento', backref='processo', lazy=True, cascade="all, delete-orphan")

    def __repr__(self):
        return f'<Processo {self.numero}>'

# Item do processo (produto + quantidades)
class ItemProcesso(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    processo_id = db.Column(db.Integer, db.ForeignKey('processo.id'), nullable=False)
    produto_ipc = db.Column(db.String(20), db.ForeignKey('produto.ipc'), nullable=False)
    quantidade = db.Column(db.Float, nullable=False)
    peso = db.Column(db.Float)
    valor_unitario = db.Column(db.Float)
    valor_total = db.Column(db.Float)  # pode ser calculado

    def __repr__(self):
        return f'<Item {self.produto_ipc} - {self.quantidade}>'

# Documento
class Documento(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    tipo = db.Column(db.String(50), nullable=False)  # Invoice, Packing List, COA, COO, BL, etc.
    numero = db.Column(db.String(50), nullable=False)
    emissor = db.Column(db.String(100))
    data_doc = db.Column(db.Date)
    observacao = db.Column(db.String(200))
    processo_id = db.Column(db.Integer, db.ForeignKey('processo.id'), nullable=False)

    def __repr__(self):
        return f'<Documento {self.tipo} {self.numero}>'

# Log de alterações
class Log(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    usuario = db.Column(db.String(80), nullable=False)
    acao = db.Column(db.String(20), nullable=False)  # CREATE, UPDATE, DELETE
    tabela = db.Column(db.String(50), nullable=False)
    registro_id = db.Column(db.Integer)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    dados_anteriores = db.Column(db.Text)

    def __repr__(self):
        return f'<Log {self.usuario} - {self.acao} em {self.tabela}>'