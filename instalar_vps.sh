#!/usr/bin/env bash
# Instala o Trunfo da Lotofácil num VPS Ubuntu (Hostinger), com HTTPS (cadeado).
# Rode como root, no Terminal do navegador da Hostinger:
#   curl -fsSLo instalar.sh https://raw.githubusercontent.com/lobistatv/trunfo-lotofacil-dados/servidor/instalar_vps.sh && bash instalar.sh
# Pode rodar de novo quantas vezes quiser: ele pula o que já está pronto.
# Endereço próprio (domínio) no futuro:  DOMINIO=meusite.com.br bash instalar.sh
set -euo pipefail

REPO="git@github.com:lobistatv/trunfo-lotofacil.git"
PASTA=/opt/trunfo
USUARIO=trunfo
CHAVE=/home/$USUARIO/.ssh/id_ed25519
SEGREDOS=$PASTA/.streamlit/secrets.toml

aviso() { printf '\n\033[1;32m==> %s\033[0m\n' "$*"; }
pare()  { printf '\n\033[1;31m!! %s\033[0m\n' "$*"; exit 1; }
[ "$(id -u)" = 0 ] || pare "Rode como root (o Terminal da Hostinger já entra como root)."

# ---------- 1. Endereço do site ----------
IP=$(ip -4 route get 1.1.1.1 | awk '{for(i=1;i<NF;i++) if($i=="src") print $(i+1)}')
# Rodando de novo: mantém o domínio que já está no Caddy (ex.: cartafacil.tech)
if [ -z "${DOMINIO:-}" ] && [ -f /etc/caddy/Caddyfile ]; then
  ATUAL=$(awk 'NF{print $1; exit}' /etc/caddy/Caddyfile)
  case "$ATUAL" in *sslip.io|*hstgr.cloud|""|":"*|"{"|"#"*) ;; *) DOMINIO=$ATUAL ;; esac
fi
if [ -z "${DOMINIO:-}" ]; then
  NOME=$(hostname -f 2>/dev/null || hostname)
  IPS_DO_NOME=" $( (getent ahostsv4 "$NOME" || true) | awk '{print $1}' | sort -u | tr '\n' ' ') "
  if [[ "$NOME" == *.* && "$IPS_DO_NOME" == *" $IP "* ]]; then
    DOMINIO=$NOME                      # ex.: srv123456.hstgr.cloud (vem com o VPS)
  else
    DOMINIO="${IP//./-}.sslip.io"      # endereço provisório que aponta para o IP
  fi
fi
aviso "Endereço do site: https://$DOMINIO"

# ---------- 2. Programas do sistema ----------
aviso "Instalando programas do sistema (uns 3 minutos)"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq git curl ufw debian-keyring debian-archive-keyring apt-transport-https gnupg >/dev/null
if ! command -v caddy >/dev/null; then
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/gpg.key | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt > /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -qq && apt-get install -y -qq caddy >/dev/null
fi

# Memória extra no disco (swap), para a Mega-Sena não derrubar o site
if ! swapon --show | grep -q /swapfile; then
  aviso "Criando 4 GB de memória extra no disco (swap)"
  fallocate -l 4G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
  grep -q /swapfile /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

# Firewall: só SSH e site
ufw allow OpenSSH >/dev/null; ufw allow 80/tcp >/dev/null; ufw allow 443/tcp >/dev/null
ufw --force enable >/dev/null

# ---------- 3. Usuário do site e chave do GitHub ----------
id $USUARIO >/dev/null 2>&1 || useradd -m -s /bin/bash $USUARIO
if [ ! -f "$CHAVE" ]; then
  sudo -H -u $USUARIO mkdir -p -m 700 /home/$USUARIO/.ssh
  sudo -H -u $USUARIO ssh-keygen -q -t ed25519 -N "" -C "vps-trunfo" -f "$CHAVE"
fi
sudo -H -u $USUARIO bash -c "ssh-keyscan -t ed25519 github.com >> ~/.ssh/known_hosts 2>/dev/null; sort -u -o ~/.ssh/known_hosts ~/.ssh/known_hosts"

if [ ! -d $PASTA/.git ]; then
  until sudo -H -u $USUARIO git ls-remote "$REPO" >/dev/null 2>&1; do
    echo
    echo "-------------------------------------------------------------------------"
    echo " O VPS precisa de licença para baixar o código (o repositório é privado)."
    echo " Copie a linha abaixo INTEIRA (começa com ssh-ed25519) e mande para o Claude:"
    echo
    cat "$CHAVE.pub"
    echo
    echo "-------------------------------------------------------------------------"
    read -rp " Quando a chave estiver cadastrada no GitHub, aperte Enter... " _
  done
  aviso "Baixando o código do site"
  install -d -o $USUARIO -g $USUARIO $PASTA
  sudo -H -u $USUARIO git clone -q "$REPO" $PASTA
fi

# ---------- 4. Python e bibliotecas ----------
aviso "Instalando o Python e as bibliotecas do site (uns 2 minutos)"
sudo -H -u $USUARIO bash -c 'command -v ~/.local/bin/uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null'
sudo -H -u $USUARIO bash -c "cd $PASTA && ~/.local/bin/uv venv -q --allow-existing --python 3.12 .venv && ~/.local/bin/uv pip install -q --python .venv -r requirements.txt"

# Configuração do Streamlit no servidor (só escuta por dentro; quem fala com a internet é o Caddy)
sudo -H -u $USUARIO mkdir -p $PASTA/.streamlit
cat > $PASTA/.streamlit/config.toml <<EOF
[server]
headless = true
address = "127.0.0.1"
port = 8501

[browser]
gatherUsageStats = false
EOF
chown $USUARIO:$USUARIO $PASTA/.streamlit/config.toml
grep -qxF '.streamlit/config.toml' $PASTA/.git/info/exclude 2>/dev/null || echo '.streamlit/config.toml' >> $PASTA/.git/info/exclude

# ---------- 5. Segredos (login Google e Supabase) ----------
if [ ! -s "$SEGREDOS" ] || grep -q "COLE_AQUI" "$SEGREDOS"; then
  [ -s "$SEGREDOS" ] || install -o $USUARIO -g $USUARIO -m 600 /dev/null "$SEGREDOS"
  echo
  echo "-------------------------------------------------------------------------"
  echo " Agora os SEGREDOS do site (os mesmos do Streamlit Cloud)."
  echo " 1. Em share.streamlit.io, nos ⋮ do app > Settings > Secrets, copie TUDO."
  echo " 2. Aperte Enter aqui. Vai abrir um editor vazio."
  echo " 3. Cole com o botão direito do mouse (ou Ctrl+Shift+V)."
  echo " 4. Salve e saia: Ctrl+O, Enter, Ctrl+X."
  echo " (Não precisa mexer no redirect_uri: este programa troca sozinho.)"
  echo "-------------------------------------------------------------------------"
  read -rp " Aperte Enter para abrir o editor... " _
  nano "$SEGREDOS"
fi
chown $USUARIO:$USUARIO "$SEGREDOS"; chmod 600 "$SEGREDOS"
grep -q '^\[auth\]' "$SEGREDOS" || pare "Os segredos estão sem a parte [auth]. Rode de novo e cole tudo do Streamlit."
# Endereço de volta do login Google = o endereço deste servidor
sed -i -E "s#^redirect_uri *=.*#redirect_uri = \"https://$DOMINIO/oauth2callback\"#" "$SEGREDOS"
grep -q '^EXIGIR_LOGIN' "$SEGREDOS" || sed -i '1i EXIGIR_LOGIN = true' "$SEGREDOS"

# Nada mais pode estar usando as portas do site (80 e 443)
if ss -ltnp | grep -E ':(80|443) ' | grep -vq caddy; then
  ss -ltnp | grep -E ':(80|443) '
  pare "Outro programa já usa a porta 80 ou 443 (veja acima). Mande este texto para o Claude."
fi

# ---------- 6. Site ligado o tempo todo ----------
aviso "Ligando o site"
cat > /etc/systemd/system/trunfo.service <<EOF
[Unit]
Description=Trunfo da Lotofacil (Streamlit)
After=network-online.target
Wants=network-online.target

[Service]
User=$USUARIO
WorkingDirectory=$PASTA
Environment=TRUNFO_MEGA_PASTA=/home/$USUARIO/mega
ExecStart=$PASTA/.venv/bin/streamlit run app_cartas.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

# Comando para atualizar o site com a última versão do GitHub:  trunfo-atualizar
cat > /usr/local/bin/trunfo-atualizar <<EOF
#!/usr/bin/env bash
set -e
cd $PASTA
antes=\$(sudo -H -u $USUARIO git rev-parse HEAD)
sudo -H -u $USUARIO git pull -q --ff-only
depois=\$(sudo -H -u $USUARIO git rev-parse HEAD)
if [ "\$antes" != "\$depois" ] || [ "\${1:-}" = "--forcar" ]; then
  sudo -H -u $USUARIO /home/$USUARIO/.local/bin/uv pip install -q --python .venv -r requirements.txt
  systemctl restart trunfo
  echo "Site atualizado e reiniciado."
else
  echo "O site já está na última versão."
fi
EOF
chmod +x /usr/local/bin/trunfo-atualizar

# Atualiza sozinho toda madrugada (04:30), se tiver novidade no GitHub
cat > /etc/systemd/system/trunfo-atualizar.service <<EOF
[Unit]
Description=Atualiza o Trunfo com o GitHub
[Service]
Type=oneshot
ExecStart=/usr/local/bin/trunfo-atualizar
EOF
cat > /etc/systemd/system/trunfo-atualizar.timer <<EOF
[Unit]
Description=Atualiza o Trunfo toda madrugada
[Timer]
OnCalendar=*-*-* 04:30:00
Persistent=true
[Install]
WantedBy=timers.target
EOF

# Cadeado (HTTPS) automático e repasse para o Streamlit
cat > /etc/caddy/Caddyfile <<EOF
$DOMINIO {
    encode gzip
    reverse_proxy 127.0.0.1:8501
}
EOF
PROVISORIO="${IP//./-}.sslip.io"
if [ "$DOMINIO" != "$PROVISORIO" ] && [[ "$DOMINIO" != *hstgr.cloud ]]; then
  # domínio próprio: o www e o endereço provisório levam para ele
  cat >> /etc/caddy/Caddyfile <<EOF

www.$DOMINIO, $PROVISORIO {
    redir https://$DOMINIO{uri} permanent
}
EOF
fi

timedatectl set-timezone America/Sao_Paulo || true
systemctl daemon-reload
systemctl enable -q --now trunfo trunfo-atualizar.timer
systemctl restart trunfo
systemctl reload caddy 2>/dev/null || systemctl restart caddy

aviso "Esperando o site responder"
for _ in $(seq 1 30); do curl -fs http://127.0.0.1:8501/_stcore/health >/dev/null && break; sleep 2; done
curl -fs http://127.0.0.1:8501/_stcore/health >/dev/null || { journalctl -u trunfo -n 30 --no-pager; pare "O site não respondeu. Mande este texto para o Claude."; }

echo
echo "========================================================================="
echo " PRONTO! O site está em:   https://$DOMINIO"
echo
echo " Falta uma coisa no Google (senão o login dá erro):"
echo "   console.cloud.google.com > Google Auth Platform > Clientes > Site Trunfo"
echo "   > URIs de redirecionamento autorizados > Adicionar URI:"
echo "     https://$DOMINIO/oauth2callback"
echo
echo " A primeira visita demora uns minutos (o site baixa o banco de cartas)."
echo " Atualizar o site com o GitHub a qualquer hora:  trunfo-atualizar"
echo "========================================================================="
