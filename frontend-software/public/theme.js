// Sets the theme before the first paint.
try {
  if (localStorage.getItem("theme") === "light") document.documentElement.dataset.theme = "light";
} catch {
  // Storage can be blocked; dark is the default.
}
