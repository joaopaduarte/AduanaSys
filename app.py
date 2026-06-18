from flask import Flask, render_template, request, redirect, url_for, flash, make_response, session
from config import Config
from models import db, Usuario, Exportador, Produto, Processo, ItemProcesso, Documento, Log
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from utils import admin_required
from datetime import datetime, date
import io
from xhtml2pdf import pisa
import os
import json

app = Flask(__name__)
app.config.from_object(Config)

# Cria a pasta do banco
os.makedirs(os.path.join(os.path.dirname(__file__), 'instance'), exist_ok=True)

db.init_app(app)


csrf = CSRFProtect(app)

# Extensões de imagem permitidas no upload de logo
EXTENSOES_LOGO = {'png', 'jpg', 'jpeg'}

# Config Login
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Faça login para acessar esta página.'

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(Usuario, int(user_id))

# ------------------------------------------------------------
# Funções auxiliares
# ------------------------------------------------------------
def gerar_numero_processo(modalidade):
    ano = datetime.utcnow().year
    prefixo = f"{modalidade}{ano}"
    try:
        ultimo = (
            Processo.query
            .filter(Processo.numero.startswith(prefixo))
            .order_by(Processo.numero.desc())
            .with_for_update()
            .first()
        )
        seq = int(ultimo.numero[-4:]) + 1 if ultimo else 1
    except Exception:
        seq = 1
    return f"{prefixo}{seq:04d}"

def serializar_modelo(obj):
    if obj is None:
        return None
    dados = {}
    for col in obj.__table__.columns:
        val = getattr(obj, col.name)
        if hasattr(val, 'isoformat'):
            val = val.isoformat()
        dados[col.name] = val
    return dados

def registrar_log(usuario, acao, tabela, registro_id, dados_anteriores=None):
    log = Log(
        usuario=usuario,
        acao=acao,
        tabela=tabela,
        registro_id=registro_id,
        dados_anteriores=json.dumps(dados_anteriores, ensure_ascii=False) if dados_anteriores else None
    )
    db.session.add(log)
    db.session.commit()

def calcular_valor_total_processo(processo_id):
    
    total = db.session.query(db.func.sum(ItemProcesso.valor_total)).filter(ItemProcesso.processo_id == processo_id).scalar()
    return total or 0.0

# ------------------------------------------------------------
# Rotas de autenticação
# ------------------------------------------------------------
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        user = Usuario.query.filter_by(username=username).first()
        if user and check_password_hash(user.password, password):
            login_user(user)
            flash('Login realizado com sucesso!', 'success')
            return redirect(url_for('index'))
        else:
            flash('Usuário ou senha inválidos.', 'danger')
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Desconectado.', 'info')
    return redirect(url_for('login'))

# ------------------------------------------------------------
# Página inicial (lista de processos)
# ------------------------------------------------------------
@app.route('/')
@login_required
def index():
    page = request.args.get('page', 1, type=int)
    filtro_modalidade = request.args.get('modalidade', '').strip()
    filtro_status = request.args.get('status', '').strip()
    filtro_exportador = request.args.get('exportador', '').strip()
    filtro_data_ini = request.args.get('data_ini', '').strip()
    filtro_data_fim = request.args.get('data_fim', '').strip()

    query = Processo.query
    if filtro_modalidade:
        query = query.filter(Processo.modalidade == filtro_modalidade)
    if filtro_status:
        query = query.filter(Processo.status == filtro_status)
    if filtro_exportador:
        query = query.join(Exportador).filter(Exportador.nome.ilike(f'%{filtro_exportador}%'))
    if filtro_data_ini:
        try:
            query = query.filter(Processo.data_abertura >= datetime.strptime(filtro_data_ini, '%Y-%m-%d'))
        except ValueError:
            pass
    if filtro_data_fim:
        try:
            query = query.filter(Processo.data_abertura <= datetime.strptime(filtro_data_fim, '%Y-%m-%d').replace(hour=23, minute=59, second=59))
        except ValueError:
            pass

    pagination = query.order_by(Processo.data_abertura.desc()).paginate(page=page, per_page=20, error_out=False)
    exportadores = Exportador.query.order_by(Exportador.nome).all()
    return render_template('index.html', processos=pagination.items, pagination=pagination,
                           exportadores=exportadores, modalidades=Config.MODALIDADES,
                           filtro_modalidade=filtro_modalidade, filtro_status=filtro_status,
                           filtro_exportador=filtro_exportador, filtro_data_ini=filtro_data_ini,
                           filtro_data_fim=filtro_data_fim)

# ------------------------------------------------------------
# CRUD de Exportadores (apenas admin)
# ------------------------------------------------------------
@app.route('/exportadores')
@login_required
@admin_required
def listar_exportadores():
    exportadores = Exportador.query.order_by(Exportador.nome).all()
    return render_template('exportadores.html', exportadores=exportadores)

@app.route('/exportador/novo', methods=['GET', 'POST'])
@login_required
@admin_required
def novo_exportador():
    if request.method == 'POST':
        nome = request.form['nome']
        if not nome:
            flash('Nome é obrigatório.', 'danger')
            return render_template('form_exportador.html')
        if Exportador.query.filter_by(nome=nome).first():
            flash('Exportador já cadastrado.', 'warning')
            return render_template('form_exportador.html')
        exportador = Exportador(
            nome=nome,
            endereco=request.form.get('endereco'),
            cnpj=request.form.get('cnpj'),
            contato=request.form.get('contato'),
            telefone=request.form.get('telefone'),
            email=request.form.get('email')
        )
        db.session.add(exportador)
        db.session.commit()
        registrar_log(current_user.username, 'CREATE', 'exportador', exportador.id)
        flash('Exportador criado!', 'success')
        return redirect(url_for('listar_exportadores'))
    return render_template('form_exportador.html')

@app.route('/exportador/editar/<int:id>', methods=['GET', 'POST'])
@login_required
@admin_required
def editar_exportador(id):
    exportador = db.get_or_404(Exportador, id)
    if request.method == 'POST':
        anterior = serializar_modelo(exportador)
        exportador.nome = request.form['nome']
        exportador.endereco = request.form.get('endereco')
        exportador.cnpj = request.form.get('cnpj')
        exportador.contato = request.form.get('contato')
        exportador.telefone = request.form.get('telefone')
        exportador.email = request.form.get('email')
        db.session.commit()
        registrar_log(current_user.username, 'UPDATE', 'exportador', exportador.id, anterior)
        flash('Exportador atualizado!', 'success')
        return redirect(url_for('listar_exportadores'))
    return render_template('form_exportador.html', exportador=exportador)

@app.route('/exportador/deletar/<int:id>', methods=['POST'])
@login_required
@admin_required
def deletar_exportador(id):
    exportador = db.get_or_404(Exportador, id)
    # Verificar se há processos vinculados
    if Processo.query.filter_by(exportador_id=id).first():
        flash('Não é possível excluir: há processos vinculados.', 'danger')
        return redirect(url_for('listar_exportadores'))
    anterior = serializar_modelo(exportador)
    db.session.delete(exportador)
    db.session.commit()
    registrar_log(current_user.username, 'DELETE', 'exportador', id, anterior)
    flash('Exportador removido.', 'success')
    return redirect(url_for('listar_exportadores'))

# ------------------------------------------------------------
# CRUD de Produtos (apenas admin)
# ------------------------------------------------------------
@app.route('/produtos')
@login_required
@admin_required
def listar_produtos():
    produtos = Produto.query.order_by(Produto.ipc).all()
    return render_template('produtos.html', produtos=produtos)

@app.route('/produto/novo', methods=['GET', 'POST'])
@login_required
@admin_required
def novo_produto():
    if request.method == 'POST':
        ipc = request.form['ipc']
        if not ipc:
            flash('IPC é obrigatório.', 'danger')
            return render_template('form_produto.html')
        if db.session.get(Produto, ipc):
            flash('Produto com este IPC já existe.', 'warning')
            return render_template('form_produto.html')
        produto = Produto(
            ipc=ipc,
            ncm=request.form['ncm'],
            descricao=request.form['descricao'],
            unidade_medida=request.form.get('unidade_medida'),
            peso_padrao=request.form.get('peso_padrao', type=float)
        )
        db.session.add(produto)
        db.session.commit()
        registrar_log(current_user.username, 'CREATE', 'produto', ipc)  # registro_id é a string IPC
        flash('Produto criado!', 'success')
        return redirect(url_for('listar_produtos'))
    return render_template('form_produto.html')

@app.route('/produto/editar/<ipc>', methods=['GET', 'POST'])
@login_required
@admin_required
def editar_produto(ipc):
    produto = db.get_or_404(Produto, ipc)
    if request.method == 'POST':
        anterior = serializar_modelo(produto)
        produto.ncm = request.form['ncm']
        produto.descricao = request.form['descricao']
        produto.unidade_medida = request.form.get('unidade_medida')
        produto.peso_padrao = request.form.get('peso_padrao', type=float)
        db.session.commit()
        registrar_log(current_user.username, 'UPDATE', 'produto', ipc, anterior)
        flash('Produto atualizado!', 'success')
        return redirect(url_for('listar_produtos'))
    return render_template('form_produto.html', produto=produto)

@app.route('/produto/deletar/<ipc>', methods=['POST'])
@login_required
@admin_required
def deletar_produto(ipc):
    produto = db.get_or_404(Produto, ipc)
    # Verificar se está em uso
    if ItemProcesso.query.filter_by(produto_ipc=ipc).first():
        flash('Produto está vinculado a itens de processos.', 'danger')
        return redirect(url_for('listar_produtos'))
    anterior = serializar_modelo(produto)
    db.session.delete(produto)
    db.session.commit()
    registrar_log(current_user.username, 'DELETE', 'produto', ipc, anterior)
    flash('Produto removido.', 'success')
    return redirect(url_for('listar_produtos'))

# ------------------------------------------------------------
# CRUD de Processos (operador e admin)
# ------------------------------------------------------------
@app.route('/processo/novo', methods=['GET', 'POST'])
@login_required
def novo_processo():
    exportadores = Exportador.query.order_by(Exportador.nome).all()
    produtos = Produto.query.order_by(Produto.ipc).all()
    modalidades = Config.MODALIDADES
    incoterms = Config.INCOTERMS
    condicoes = Config.CONDICOES_PAGAMENTO
    moedas = Config.MOEDAS

    if request.method == 'POST':
        # Dados básicos
        modalidade = request.form['modalidade']
        exportador_id = request.form['exportador_id']
        if not modalidade or not exportador_id:
            flash('Modalidade e Exportador são obrigatórios.', 'danger')
            return render_template('form_processo.html', exportadores=exportadores, produtos=produtos,
                                   modalidades=modalidades, incoterms=incoterms, condicoes=condicoes)
        # Gera número automaticamente
        numero = gerar_numero_processo(modalidade)

        # Datas
        eta_carga_str = request.form.get('eta_carga', '').strip()
        vencimento_str = request.form.get('vencimento', '').strip()
        eta_carga = vencimento = None
        try:
            eta_carga = datetime.strptime(eta_carga_str, '%Y-%m-%d').date() if eta_carga_str else None
        except ValueError:
            flash('Data de ETA inválida. Use o formato AAAA-MM-DD.', 'danger')
            return render_template('form_processo.html', exportadores=exportadores, produtos=produtos,
                                   modalidades=modalidades, incoterms=incoterms, condicoes=condicoes)
        try:
            vencimento = datetime.strptime(vencimento_str, '%Y-%m-%d').date() if vencimento_str else None
        except ValueError:
            flash('Data de vencimento inválida. Use o formato AAAA-MM-DD.', 'danger')
            return render_template('form_processo.html', exportadores=exportadores, produtos=produtos,
                                   modalidades=modalidades, incoterms=incoterms, condicoes=condicoes)

        # Cria processo
        processo = Processo(
            numero=numero,
            modalidade=modalidade,
            exportador_id=exportador_id,
            data_abertura=datetime.utcnow(),
            eta_carga=eta_carga,
            local_embarque=request.form.get('local_embarque'),
            local_chegada=request.form.get('local_chegada'),
            moeda=request.form.get('moeda'),
            valor_total=0.0,  # será atualizado após itens
            incoterm=request.form.get('incoterm'),
            condicao_pagamento=request.form.get('condicao_pagamento'),
            vencimento=vencimento
        )
        db.session.add(processo)
        db.session.commit()
        registrar_log(current_user.username, 'CREATE', 'processo', processo.id)

        # Processar itens (recebidos via campos dinâmicos)
        # Esperamos listas: ipc[], quantidade[], peso[], valor_unitario[], valor_total[]
        ipcs = request.form.getlist('ipc[]')
        quantidades = request.form.getlist('quantidade[]')
        pesos = request.form.getlist('peso[]')
        val_unit = request.form.getlist('valor_unitario[]')
        val_total = request.form.getlist('valor_total[]')

        for i in range(len(ipcs)):
            if ipcs[i] and quantidades[i]:
                item = ItemProcesso(
                    processo_id=processo.id,
                    produto_ipc=ipcs[i],
                    quantidade=float(quantidades[i]),
                    peso=float(pesos[i]) if pesos[i] else None,
                    valor_unitario=float(val_unit[i]) if val_unit[i] else None,
                    valor_total=float(val_total[i]) if val_total[i] else None
                )
                db.session.add(item)
        db.session.commit()

        # Atualiza valor total do processo
        processo.valor_total = calcular_valor_total_processo(processo.id)
        db.session.commit()

        flash(f'Processo {numero} criado com sucesso!', 'success')
        return redirect(url_for('ver_processo', processo_id=processo.id))

    return render_template('form_processo.html', exportadores=exportadores, produtos=produtos,
                           modalidades=modalidades, incoterms=incoterms, condicoes=condicoes, moedas=moedas)

@app.route('/processo/<int:processo_id>')
@login_required
def ver_processo(processo_id):
    processo = db.get_or_404(Processo, processo_id)
    return render_template('processo.html', processo=processo)

@app.route('/processo/editar/<int:processo_id>', methods=['GET', 'POST'])
@login_required
def editar_processo(processo_id):
    processo = db.get_or_404(Processo, processo_id)
    exportadores = Exportador.query.order_by(Exportador.nome).all()
    produtos = Produto.query.order_by(Produto.ipc).all()
    modalidades = Config.MODALIDADES
    incoterms = Config.INCOTERMS
    condicoes = Config.CONDICOES_PAGAMENTO
    moedas = Config.MOEDAS

    if request.method == 'POST':
        anterior = serializar_modelo(processo)
        # Atualiza campos (modalidade não pode mudar, número fixo)
        processo.exportador_id = request.form['exportador_id']
        eta_carga_str = request.form.get('eta_carga', '').strip()
        vencimento_str = request.form.get('vencimento', '').strip()
        try:
            processo.eta_carga = datetime.strptime(eta_carga_str, '%Y-%m-%d').date() if eta_carga_str else None
        except ValueError:
            flash('Data de ETA inválida.', 'danger')
            return render_template('form_processo.html', processo=processo, exportadores=exportadores,
                                   produtos=produtos, modalidades=modalidades, incoterms=incoterms, condicoes=condicoes)
        try:
            processo.vencimento = datetime.strptime(vencimento_str, '%Y-%m-%d').date() if vencimento_str else None
        except ValueError:
            flash('Data de vencimento inválida.', 'danger')
            return render_template('form_processo.html', processo=processo, exportadores=exportadores,
                                   produtos=produtos, modalidades=modalidades, incoterms=incoterms, condicoes=condicoes)
        processo.local_embarque = request.form.get('local_embarque')
        processo.local_chegada = request.form.get('local_chegada')
        processo.moeda = request.form.get('moeda')
        processo.incoterm = request.form.get('incoterm')
        processo.condicao_pagamento = request.form.get('condicao_pagamento')
        processo.valor_total = request.form.get('valor_total', type=float) or 0.0

        # Atualizar itens: remover todos e recriar (simples e seguro)
        ItemProcesso.query.filter_by(processo_id=processo.id).delete()
        ipcs = request.form.getlist('ipc[]')
        quantidades = request.form.getlist('quantidade[]')
        pesos = request.form.getlist('peso[]')
        val_unit = request.form.getlist('valor_unitario[]')
        val_total = request.form.getlist('valor_total[]')

        for i in range(len(ipcs)):
            if ipcs[i] and quantidades[i]:
                item = ItemProcesso(
                    processo_id=processo.id,
                    produto_ipc=ipcs[i],
                    quantidade=float(quantidades[i]),
                    peso=float(pesos[i]) if pesos[i] else None,
                    valor_unitario=float(val_unit[i]) if val_unit[i] else None,
                    valor_total=float(val_total[i]) if val_total[i] else None
                )
                db.session.add(item)
        db.session.commit()
        # Recalcula valor total se não foi editado manualmente (ou mantém o informado)
        if not request.form.get('valor_total'):
            processo.valor_total = calcular_valor_total_processo(processo.id)
        db.session.commit()
        registrar_log(current_user.username, 'UPDATE', 'processo', processo.id, anterior)
        flash('Processo atualizado!', 'success')
        return redirect(url_for('ver_processo', processo_id=processo.id))

    # GET: preparar dados para o formulário
    return render_template('form_processo.html', processo=processo, exportadores=exportadores,
                           produtos=produtos, modalidades=modalidades, incoterms=incoterms,
                           condicoes=condicoes, moedas=moedas)

@app.route('/processo/<int:processo_id>/status', methods=['POST'])
@login_required
def atualizar_status(processo_id):
    processo = db.get_or_404(Processo, processo_id)
    novo_status = request.form.get('status')
    if novo_status not in ('em_andamento', 'concluido', 'arquivado'):
        flash('Status inválido.', 'danger')
        return redirect(url_for('ver_processo', processo_id=processo_id))
    anterior = serializar_modelo(processo)
    processo.status = novo_status
    db.session.commit()
    registrar_log(current_user.username, 'UPDATE', 'processo', processo_id, anterior)
    flash('Status atualizado!', 'success')
    return redirect(url_for('ver_processo', processo_id=processo_id))

@app.route('/processo/deletar/<int:processo_id>', methods=['POST'])
@login_required
@admin_required
def deletar_processo(processo_id):
    processo = db.get_or_404(Processo, processo_id)
    anterior = serializar_modelo(processo)
    # Remover itens e documentos em cascata (configurado no modelo)
    db.session.delete(processo)
    db.session.commit()
    registrar_log(current_user.username, 'DELETE', 'processo', processo_id, anterior)
    flash('Processo removido.', 'success')
    return redirect(url_for('index'))

# ------------------------------------------------------------
# CRUD de Documentos (dentro do processo)
# ------------------------------------------------------------
@app.route('/documento/novo/<int:processo_id>', methods=['GET', 'POST'])
@login_required
def novo_documento(processo_id):
    processo = db.get_or_404(Processo, processo_id)
    if request.method == 'POST':
        tipo = request.form['tipo']
        numero = request.form['numero']
        if not tipo or not numero:
            flash('Tipo e Número são obrigatórios.', 'danger')
            return render_template('form_documento.html', processo=processo)
        data_doc = request.form.get('data_doc')
        try:
            data_doc = datetime.strptime(data_doc, '%Y-%m-%d').date() if data_doc else None
        except:
            data_doc = None
        doc = Documento(
            tipo=tipo,
            numero=numero,
            emissor=request.form.get('emissor'),
            data_doc=data_doc,
            observacao=request.form.get('observacao'),
            processo_id=processo.id
        )
        db.session.add(doc)
        db.session.commit()
        registrar_log(current_user.username, 'CREATE', 'documento', doc.id)
        flash('Documento adicionado!', 'success')
        return redirect(url_for('ver_processo', processo_id=processo.id))
    return render_template('form_documento.html', processo=processo)

@app.route('/documento/deletar/<int:documento_id>', methods=['POST'])
@login_required
@admin_required
def deletar_documento(documento_id):
    doc = db.get_or_404(Documento, documento_id)
    processo_id = doc.processo_id
    anterior = serializar_modelo(doc)
    db.session.delete(doc)
    db.session.commit()
    registrar_log(current_user.username, 'DELETE', 'documento', documento_id, anterior)
    flash('Documento removido.', 'warning')
    return redirect(url_for('ver_processo', processo_id=processo_id))

# ------------------------------------------------------------
# Visualização de Logs (apenas admin)
# ------------------------------------------------------------
@app.route('/logs')
@login_required
@admin_required
def listar_logs():
    logs = Log.query.order_by(Log.timestamp.desc()).limit(200).all()
    return render_template('logs.html', logs=logs)

# ------------------------------------------------------------
# Upload de Logo (apenas admin)
# ------------------------------------------------------------
@app.route('/config/logo', methods=['GET', 'POST'])
@login_required
@admin_required
def configurar_logo():
    if request.method == 'POST':
        if 'logo' not in request.files:
            flash('Nenhum arquivo enviado.', 'danger')
            return redirect(url_for('configurar_logo'))
        file = request.files['logo']
        if file.filename == '':
            flash('Nenhum arquivo selecionado.', 'danger')
            return redirect(url_for('configurar_logo'))
        # Valida a extensão real do arquivo antes de salvar
        nome_seguro = secure_filename(file.filename)
        extensao = nome_seguro.rsplit('.', 1)[-1].lower() if '.' in nome_seguro else ''
        if extensao not in EXTENSOES_LOGO:
            flash('Formato inválido. Envie uma imagem PNG ou JPG.', 'danger')
            return redirect(url_for('configurar_logo'))
        file.save(os.path.join(app.static_folder, 'logo.png'))
        flash('Logo atualizada com sucesso!', 'success')
        return redirect(url_for('configurar_logo'))
    logo_exists = os.path.exists(os.path.join(app.static_folder, 'logo.png'))
    return render_template('config_logo.html', logo_exists=logo_exists)

# ------------------------------------------------------------
# Geração da Capa PDF
# ------------------------------------------------------------
@app.route('/capa/<int:processo_id>')
@login_required
def gerar_capa(processo_id):
    processo = db.get_or_404(Processo, processo_id)
    # Renderiza o HTML da capa
    html_content = render_template('capa_pdf.html', processo=processo, now=datetime.now())
    # Converte para PDF
    pdf_file = io.BytesIO()
    pisa_status = pisa.CreatePDF(html_content, dest=pdf_file)
    if pisa_status.err:
        flash('Erro ao gerar PDF', 'danger')
        return redirect(url_for('ver_processo', processo_id=processo.id))
    pdf_file.seek(0)
    response = make_response(pdf_file.read())
    response.headers['Content-Type'] = 'application/pdf'
    response.headers['Content-Disposition'] = f'inline; filename={processo.numero} Capa.pdf'
    return response

# ------------------------------------------------------------
# Handlers de erro
# ------------------------------------------------------------
@app.errorhandler(404)
def pagina_nao_encontrada(e):
    return render_template('404.html'), 404

@app.errorhandler(500)
def erro_interno(e):
    db.session.rollback()
    return render_template('500.html'), 500

# ------------------------------------------------------------
# CRUD de Usuários (apenas admin)
# ------------------------------------------------------------
@app.route('/usuarios')
@login_required
@admin_required
def listar_usuarios():
    usuarios = Usuario.query.order_by(Usuario.username).all()
    return render_template('usuarios.html', usuarios=usuarios)

@app.route('/usuario/novo', methods=['GET', 'POST'])
@login_required
@admin_required
def novo_usuario():
    if request.method == 'POST':
        username = request.form['username'].strip()
        nome_completo = request.form.get('nome_completo', '').strip()
        perfil = request.form.get('perfil', 'operador')
        password = request.form.get('password', '').strip()
        if not username or not password:
            flash('Username e senha são obrigatórios.', 'danger')
            return render_template('form_usuario.html')
        if Usuario.query.filter_by(username=username).first():
            flash('Username já existe.', 'warning')
            return render_template('form_usuario.html')
        usuario = Usuario(
            username=username,
            nome_completo=nome_completo,
            perfil=perfil,
            password=generate_password_hash(password),
            ativo=True
        )
        db.session.add(usuario)
        db.session.commit()
        registrar_log(current_user.username, 'CREATE', 'usuario', usuario.id)
        flash(f'Usuário {username} criado!', 'success')
        return redirect(url_for('listar_usuarios'))
    return render_template('form_usuario.html')

@app.route('/usuario/editar/<int:usuario_id>', methods=['GET', 'POST'])
@login_required
@admin_required
def editar_usuario(usuario_id):
    usuario = db.get_or_404(Usuario, usuario_id)
    if request.method == 'POST':
        anterior = serializar_modelo(usuario)
        usuario.nome_completo = request.form.get('nome_completo', '').strip()
        usuario.perfil = request.form.get('perfil', 'operador')
        nova_senha = request.form.get('password', '').strip()
        if nova_senha:
            usuario.password = generate_password_hash(nova_senha)
        db.session.commit()
        registrar_log(current_user.username, 'UPDATE', 'usuario', usuario_id, anterior)
        flash('Usuário atualizado!', 'success')
        return redirect(url_for('listar_usuarios'))
    return render_template('form_usuario.html', usuario=usuario)

@app.route('/usuario/<int:usuario_id>/toggle', methods=['POST'])
@login_required
@admin_required
def toggle_usuario(usuario_id):
    usuario = db.get_or_404(Usuario, usuario_id)
    if usuario.id == current_user.id:
        flash('Você não pode desativar sua própria conta.', 'danger')
        return redirect(url_for('listar_usuarios'))
    anterior = serializar_modelo(usuario)
    usuario.ativo = not usuario.ativo
    db.session.commit()
    estado = 'ativado' if usuario.ativo else 'desativado'
    registrar_log(current_user.username, 'UPDATE', 'usuario', usuario_id, anterior)
    flash(f'Usuário {usuario.username} {estado}.', 'success')
    return redirect(url_for('listar_usuarios'))

# ------------------------------------------------------------
# Inicialização do banco e criação de usuários padrão
# ------------------------------------------------------------
with app.app_context():
    db.create_all()
    # Criar usuário admin se não existir
    if not Usuario.query.filter_by(username='admin').first():
        admin = Usuario(
            username='admin',
            password=generate_password_hash('admin123'),
            perfil='admin',
            nome_completo='Administrador'
        )
        db.session.add(admin)
    if not Usuario.query.filter_by(username='operador').first():
        operador = Usuario(
            username='operador',
            password=generate_password_hash('operador123'),
            perfil='operador',
            nome_completo='Operador'
        )
        db.session.add(operador)
    db.session.commit()

if __name__ == '__main__':
    app.run(debug=True)