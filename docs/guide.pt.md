# Guia de instalação do Vigia

Este repositório instala o Vigia inteiro numa máquina com Docker: o painel central, o login, os módulos
que você escolher, um PostgreSQL e HTTPS para todos. O [README](../README.md), em inglês, tem os detalhes.

## 1. Do que você precisa

- Uma máquina Linux (amd64 ou arm64) com 2 GB de memória, 4 de preferência (e mais seguro com o
  `valida`), e 10 GB de disco.
- Docker com Compose 2.24 ou mais novo, git e cron, e um usuário que possa usar o Docker.
- Um registro DNS `*.seu-dominio` apontando para a máquina, com as portas 80 e 443 abertas para a
  internet: é por elas que o Let's Encrypt confere os certificados. Numa rede fechada, use `TLS=internal`.
- Uma conta de e-mail para mandar convites e trocas de senha. Dá para configurar depois.

## 2. Instale

```sh
git clone https://gitlab.gutocarvalho.net/open/vigia/instala.git && cd instala
cp vigia.conf.example vigia.conf     # domínio, seu e-mail, sua organização, os módulos
./vigia smtp-password                # só se você preencheu SMTP_USER
./vigia check                        # a máquina está pronta? Não muda nada
./vigia up
```

O `up` termina conferindo cada endereço, cada login e o token de cada módulo. Se algo falhar, leia a
mensagem, corrija e rode de novo: ele continua de onde parou.

Se preferir, abra o seu agente nesta pasta e peça:

> Siga `skills/vigia-install/SKILL.md` e instale o Vigia nesta máquina.

## 3. Entre

O primeiro acesso está em `state/first-sign-in.txt`. Abra o endereço, troque a senha, cadastre o segundo
fator e apague o arquivo.

| Endereço | O que é |
|---|---|
| `vigia.seu-dominio` | o painel central, com todos os módulos |
| `login.seu-dominio` | o login, um só para todos os painéis |
| `monitora.seu-dominio` | está tudo no ar? |
| `rastreia.seu-dominio` | tem algo vulnerável? |
| `atualiza.seu-dominio` | tem algo desatualizado? |
| `registra.seu-dominio` | o que foi atualizado? |
| `fareja.seu-dominio` | alguém abusando do seu GitLab ou Forgejo? |
| `inspeciona.seu-dominio` | o cluster Kubernetes está seguro? |
| `valida.seu-dominio` | o que um estranho acharia nos seus endereços web? |
| `atende.seu-dominio` | alguém esperando resposta nos seus espelhos? |

Os quatro últimos são adicionais: só entram se você colocar em `MODULES`.

## 4. Deixe com a sua cara

As configurações de cada módulo estão em `config/<módulo>/<módulo>.yaml`. Edite e rode
`./vigia restart`. O instalador não mexe mais num arquivo que você mudou.

- **monitora**: as máquinas que ele mede, em `hosts`. Ele começa por esta. Quem mede roda fora do
  contêiner, pelo cron, porque usa as suas chaves SSH.
- **rastreia**: os produtos que você usa.
- **atualiza**: o que ele acompanha, e as máquinas ou o repositório que ele lê.

Os adicionais sobem funcionando, mas vazios: diga a cada um o que olhar.

- **fareja**: as suas forjas, em `forges`, e o token de leitura de um administrador de cada uma em
  `config/fareja-worker.env`. A primeira ronda é à meia-noite; no painel dá para pedir uma antes.
- **inspeciona**: quem lê o cluster roda dentro dele e entrega neste painel. Os passos estão no README, em
  *The additional modules*.
- **valida**: em `targets.domains`, os domínios que podem ser testados. Ele começa com o seu. Teste só o
  que é seu ou o que você tem permissão para testar. Os alvos se cadastram no painel, e os testes rodam
  entre 1h e 6h.
- **atende**: em `sources` e `repos`, os espelhos dos seus repositórios. O token vai em
  `config/atende-worker.env`; sem ele, o GitHub mostra as issues e os PRs públicos, mas não os alertas de
  segurança. Ele não responde a ninguém, a menos que você ligue o `replies`.

Segredos extras, como o token de um bot, vão em `config/<serviço>.env`, com `chmod 600`. A lista está no
README, em *Settings*.

## 5. No dia a dia

| Comando | O que faz |
|---|---|
| `./vigia status` | o que está rodando, e se funciona |
| `./vigia up` | aplica o que mudou no `vigia.conf`, como um módulo a mais ou a menos |
| `./vigia restart` | aplica o que você editou em `config/` |
| `./vigia connect` | confere o login e o token de cada módulo, e refaz o que faltar |
| `./vigia backup` | bancos, configurações e segredos, em `backups/<data>/` |
| `./vigia restore PASTA` | volta um backup, aqui ou numa máquina nova |
| `git pull && ./vigia upgrade` | faz backup e atualiza; se falhar, volta sozinho |

O backup tem todos os segredos da instalação. Guarde uma cópia fora da máquina, criptografada.

O `restore` não apaga nada: os bancos de antes ficam com o nome `<banco>_before_<data>`, e os arquivos em
`state.before-<data>` e `config.before-<data>`.

## 6. Depois

Com o Vigia no ar, o repositório [agente](https://gitlab.gutocarvalho.net/open/vigia/agente) prepara um
agente para trabalhar com ele pela API: ler o que precisa de atenção, montar o plano, pedir o seu ok e
executar.
