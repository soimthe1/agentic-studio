// Sign-in page: theme switch, English / Arabic switch (the whole page mirrors), password reveal, submit state.
// Theme and language use the app's own storage keys, so the app opens the way they were chosen here.
const LANG_KEY = "agent_studio.lang";
const THEME_KEY = "agent_studio.theme";
const server = JSON.parse(document.getElementById("words").textContent);
const fixed = {
  en: { username: "Username", password: "Password", again: "Password again", show: "Show", hide: "Hide",
        busy: "Signing in…", lede: "Build, orchestrate and run intelligent agents.", language: "Language",
        theme: "Theme", light: "Light", dark: "Dark" },
  ar: { username: "اسم المستخدم", password: "كلمة المرور", again: "أعد كتابة كلمة المرور", show: "إظهار", hide: "إخفاء",
        busy: "جارٍ تسجيل الدخول…", lede: "ابنِ وكلاء أذكياء وشغّلهم وأدِرهم.", language: "اللغة",
        theme: "المظهر", light: "فاتح", dark: "داكن" },
};
const root = document.documentElement;
const pw = document.getElementById("password");
const reveal = document.querySelector(".reveal");
const brandName = document.title.split(" · ").pop();
let lang = "en";

const words = () => ({ ...fixed[lang], ...server[lang] });
const remember = (key, value) => { try { localStorage.setItem(key, value); } catch { /* private window: not kept */ } };
const recall = (key) => { try { return localStorage.getItem(key); } catch { return null; } };

function setLang(next) {
  lang = next === "ar" ? "ar" : "en";
  const w = words();
  root.lang = lang;
  root.dir = lang === "ar" ? "rtl" : "ltr";
  document.querySelectorAll("[data-word]").forEach((el) => {
    const key = el.dataset.word === "show" && pw.type === "text" ? "hide" : el.dataset.word;
    if (w[key]) el.textContent = w[key];
  });
  document.querySelectorAll("[data-word-label]").forEach((el) => el.setAttribute("aria-label", w[el.dataset.wordLabel]));
  document.querySelectorAll("[data-lang]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.lang === lang)));
  document.title = `${w.title} · ${brandName}`;
  remember(LANG_KEY, lang);
}

function setTheme(next) {
  const theme = next === "light" ? "light" : "dark";
  root.dataset.theme = theme;
  document.querySelectorAll("[data-theme-set]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.themeSet === theme)));
  remember(THEME_KEY, theme);
}

document.querySelectorAll("[data-lang]").forEach((b) => b.addEventListener("click", () => setLang(b.dataset.lang)));
document.querySelectorAll("[data-theme-set]").forEach((b) => b.addEventListener("click", () => setTheme(b.dataset.themeSet)));
reveal.addEventListener("click", () => {
  const show = pw.type === "password";
  pw.type = show ? "text" : "password";
  pw.toggleAttribute("data-revealed", show);
  reveal.textContent = words()[show ? "hide" : "show"];
  reveal.setAttribute("aria-pressed", String(show));
  pw.focus();
});
document.querySelector("form").addEventListener("submit", (e) => {
  const btn = e.target.querySelector("button[type=submit]");
  btn.disabled = true;
  btn.textContent = words().busy;
});

setTheme(recall(THEME_KEY) || "dark");
setLang(recall(LANG_KEY) || "en");
if (document.getElementById("form-error").hidden === false) pw.focus();
