"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.SHELL_HTML = void 0;
/**
 * Página local (data URL) do splash + login nativo do Desktop.
 *
 * Sem recursos externos, sem Node no renderer, CSP restritiva. Toda a lógica
 * privilegiada (health/readiness, login, sessão) fica no main process via
 * `window.gasflowShell` (preload com allowlist). A senha nunca é persistida.
 */
exports.SHELL_HTML = `<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8" />
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>GasFlow Desktop</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body {
    margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center;
    font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
    background: radial-gradient(circle at 20% 0%, #1e3a5f 0%, #0f1117 55%, #0a0c11 100%);
    color: #e6edf3;
  }
  .card {
    width: 100%; max-width: 420px; margin: 24px; padding: 36px 32px;
    border-radius: 18px; border: 1px solid rgba(148, 163, 184, 0.18);
    background: rgba(15, 23, 42, 0.72); box-shadow: 0 24px 80px rgba(0, 0, 0, 0.45);
  }
  .brand { display: flex; align-items: center; gap: 12px; margin-bottom: 22px; }
  .logo {
    width: 44px; height: 44px; border-radius: 12px; display: flex; align-items: center; justify-content: center;
    background: linear-gradient(135deg, #2563eb, #38bdf8); color: #fff; font-weight: 800; font-size: 18px;
  }
  h1 { margin: 0; font-size: 22px; letter-spacing: -0.02em; }
  p.sub { margin: 4px 0 0; color: #94a3b8; font-size: 13px; }
  .spinner {
    width: 34px; height: 34px; margin: 22px auto 8px; border-radius: 50%;
    border: 3px solid rgba(148, 163, 184, 0.25); border-top-color: #38bdf8; animation: spin 0.9s linear infinite;
  }
  @keyframes spin { to { transform: rotate(360deg); } }
  .status { margin: 10px 0 0; text-align: center; color: #cbd5e1; font-size: 14px; min-height: 20px; }
  .hidden { display: none !important; }
  label { display: block; margin: 14px 0 6px; font-size: 13px; color: #cbd5e1; }
  input {
    width: 100%; padding: 10px 12px; border-radius: 10px; border: 1px solid rgba(148, 163, 184, 0.28);
    background: rgba(2, 6, 23, 0.65); color: #f8fafc; font-size: 14px; outline: none;
  }
  input:focus { border-color: #38bdf8; box-shadow: 0 0 0 3px rgba(56, 189, 248, 0.18); }
  button {
    width: 100%; margin-top: 18px; padding: 11px 14px; border: 0; border-radius: 10px;
    background: linear-gradient(135deg, #2563eb, #0284c7); color: #fff; font-size: 14px; font-weight: 600;
    cursor: pointer;
  }
  button:disabled { opacity: 0.6; cursor: not-allowed; }
  button.secondary { background: rgba(148, 163, 184, 0.16); color: #e2e8f0; }
  .error {
    margin-top: 14px; padding: 10px 12px; border-radius: 10px; font-size: 13px;
    background: rgba(239, 68, 68, 0.14); color: #fca5a5; border: 1px solid rgba(239, 68, 68, 0.3);
  }
  .footnote { margin-top: 18px; text-align: center; color: #64748b; font-size: 11px; }
</style>
</head>
<body>
  <main class="card" role="main">
    <div class="brand">
      <div class="logo" aria-hidden="true">GF</div>
      <div>
        <h1>GasFlow</h1>
        <p class="sub">Desktop operacional</p>
      </div>
    </div>

    <section id="splash" aria-live="polite">
      <div class="spinner" aria-hidden="true"></div>
      <p class="status" id="splash-msg">Verificando serviços do GasFlow...</p>
    </section>

    <section id="error-view" class="hidden" role="alert">
      <p class="status" id="error-msg">Não foi possível conectar ao servidor.</p>
      <button type="button" id="retry-btn">Tentar novamente</button>
      <button type="button" id="quit-btn" class="secondary">Fechar</button>
    </section>

    <section id="login-view" class="hidden">
      <p class="sub">Entre com sua conta para acessar o painel interno.</p>
      <form id="login-form" autocomplete="on">
        <label for="username">Usuário</label>
        <input id="username" name="username" type="text" autocomplete="username" maxlength="100" required />
        <label for="password">Senha</label>
        <input id="password" name="password" type="password" autocomplete="current-password" maxlength="200" required />
        <div id="login-error" class="error hidden" role="alert"></div>
        <button type="submit" id="login-btn">Entrar</button>
      </form>
      <p class="footnote">Sessão protegida pelo cofre do sistema operacional</p>
    </section>
  </main>
  <script>
    (function () {
      var api = window.gasflowShell;
      var splash = document.getElementById('splash');
      var errorView = document.getElementById('error-view');
      var loginView = document.getElementById('login-view');
      var splashMsg = document.getElementById('splash-msg');
      var errorMsg = document.getElementById('error-msg');
      var loginForm = document.getElementById('login-form');
      var loginError = document.getElementById('login-error');
      var loginBtn = document.getElementById('login-btn');
      var usernameInput = document.getElementById('username');
      var passwordInput = document.getElementById('password');

      function show(phase, message) {
        splash.classList.toggle('hidden', phase !== 'splash');
        errorView.classList.toggle('hidden', phase !== 'error');
        loginView.classList.toggle('hidden', phase !== 'login');
        if (phase === 'splash' && message) splashMsg.textContent = message;
        if (phase === 'error') errorMsg.textContent = message || 'Não foi possível conectar ao servidor.';
        if (phase === 'login') setTimeout(function () { usernameInput.focus(); }, 30);
      }

      if (!api) {
        show('error', 'Ponte segura do Desktop indisponível.');
        return;
      }

      api.onState(function (state) { show(state.phase, state.message); });
      api.getState().then(function (state) { if (state) show(state.phase, state.message); }).catch(function () {});

      document.getElementById('retry-btn').addEventListener('click', function () {
        show('splash', 'Verificando serviços do GasFlow...');
        api.retry();
      });
      document.getElementById('quit-btn').addEventListener('click', function () { api.quit(); });

      loginForm.addEventListener('submit', function (event) {
        event.preventDefault();
        loginError.classList.add('hidden');
        var username = usernameInput.value.trim();
        var password = passwordInput.value;
        if (!username || !password) {
          loginError.textContent = 'Informe usuário e senha.';
          loginError.classList.remove('hidden');
          return;
        }
        loginBtn.disabled = true;
        loginBtn.textContent = 'Entrando...';
        api.login(username, password).then(function (result) {
          if (!result || !result.ok) {
            loginError.textContent = (result && result.error) || 'Credenciais inválidas';
            loginError.classList.remove('hidden');
            loginBtn.disabled = false;
            loginBtn.textContent = 'Entrar';
            passwordInput.value = '';
          }
        }).catch(function () {
          loginError.textContent = 'Falha ao entrar. Tente novamente.';
          loginError.classList.remove('hidden');
          loginBtn.disabled = false;
          loginBtn.textContent = 'Entrar';
        });
      });
    })();
  </script>
</body>
</html>`;
//# sourceMappingURL=shell-page.js.map