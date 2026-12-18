if ('serviceWorker' in navigator && window.isSecureContext) {
  navigator.serviceWorker.register('/sw.js').catch(console.error);
}
let installPrompt;
const appleMobile = /iPhone|iPad|iPod/.test(navigator.userAgent) ||
  (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
function updateInstallButton() {
  const button = document.getElementById('install-app');
  if (button) button.hidden = !window.isSecureContext || navigator.standalone ||
    matchMedia('(display-mode: standalone)').matches || !(appleMobile || installPrompt);
}
window.addEventListener('beforeinstallprompt', event => {
  event.preventDefault();
  installPrompt = event;
  updateInstallButton();
});
window.addEventListener('appinstalled', () => {
  installPrompt = null;
  updateInstallButton();
});
async function installEduvia() {
  if (installPrompt) {
    const event = installPrompt;
    installPrompt = null;
    updateInstallButton();
    await event.prompt();
  } else if (appleMobile) {
    alert(S.ar ? 'افتح الموقع في Safari، ثم اختر مشاركة ثم إضافة إلى الشاشة الرئيسية.' :
      'Dans Safari, touchez Partager, puis « Sur l’écran d’accueil » et « Ajouter ».');
  }
}
new MutationObserver(updateInstallButton).observe(document.getElementById('app'), {childList:true});
updateInstallButton();
