let revision=0, stats=[], saving=Promise.resolve(), pending=0, quiz=null;
const samples=[...L,...collection];
let keyOwners=[], keyOperation=null;
function speakWelcome(message){
  if(!window.speechSynthesis)return;
  const speech=new SpeechSynthesisUtterance(message);
  speech.lang=S.ar?'ar-MA':'fr-FR';
  window.speechSynthesis.cancel();
  window.speechSynthesis.speak(speech);
}
function welcomeHelp(){
  speakWelcome(S.ar?'مرحبا بك. اضغط على زر الدخول بمفتاح المرور أو اضغط على مفتاح الإدخال، ثم اتبع تعليمات الجهاز. يمكنك أيضا اختيار الدخول بالاسم والرقم.':
    'Bienvenue sur Eduvia. Appuie sur Entrée ou sur le bouton Connexion par clé d’accès. Suis ensuite les instructions de ton appareil. Tu peux aussi choisir la connexion avec ton prénom et ton identifiant.');
}
function keyWelcome(){
  return `<div class="key-entry">
  <button id="key-login" class="big" onclick="useKey('login')">
    <span aria-hidden="true">◉</span>${S.ar?'الدخول بمفتاح المرور':'Connexion par clé d’accès'}
    <small>${S.ar?'بصمة الإصبع أو الوجه أو رمز الجهاز':'Empreinte, visage ou code de l’appareil'}</small>
  </button><button class="gh" onclick="welcomeHelp()">🔊 ${S.ar?'استمع إلى التعليمات':'Écouter les instructions'}</button>
  <p id="key-status" role="status"></p></div>`;
}
function keySettings(){
  if(!S.kid)return '';
  const enrolled=keyOwners.includes(S.kid.id);
  return `<div class="c"><h2>${S.ar?'مفتاح المرور':'Clé d’accès'}</h2>
  ${enrolled?(S.ar?'المفتاح مفعّل. لتغييره، اتصل بالأستاذ.':'Clé activée. Pour la remplacer, demande au professeur de la révoquer.'):`
  <p>${S.ar?'استعمل جهازك الشخصي فقط مع ولي أمرك أو أستاذك.':'Avec ton parent ou ton professeur, active la connexion par empreinte, visage ou code sur ton appareil personnel.'}</p>
  <button onclick="useKey('register')">${S.ar?'تفعيل مفتاح المرور':'Activer ma clé d’accès'}</button>`}
  <p id="key-status" role="status"></p></div>`;
}
function keyStatus(text){
  const box=$('#key-status');
  if(box)box.textContent=text;
  if(!S.kid||autoVoice())speakWelcome(text);
}
function keyBytes(value){
  return Uint8Array.from(atob(value.replace(/-/g,'+').replace(/_/g,'/')),c=>c.charCodeAt(0));
}
function keyString(buffer){
  let raw='';
  for(const byte of new Uint8Array(buffer))raw+=String.fromCharCode(byte);
  return btoa(raw).replace(/=/g,'').replace(/\+/g,'-').replace(/\//g,'_');
}
function keyPayload(key){
  if(key.toJSON)return key.toJSON();
  const response={};
  for(const part of ['clientDataJSON','attestationObject','authenticatorData','signature','userHandle']){
    if(key.response[part])response[part]=keyString(key.response[part]);
  }
  return {id:key.id,type:key.type,rawId:keyString(key.rawId),response,clientExtensionResults:key.getClientExtensionResults()};
}
async function useKey(mode){
  if(keyOperation)return;
  const register=mode==='register',page=S.pg;
  if(!window.isSecureContext||!window.PublicKeyCredential||!navigator.credentials){
    keyStatus(S.ar?'مفتاح المرور غير متاح. استعمل الدخول العادي.':'Clé indisponible. Utilise HTTPS ou localhost et un navigateur compatible, ou connecte-toi avec ton prénom.');
    return;
  }
  const op=new AbortController();
  keyOperation=op;
  const base='/api/passkeys/'+mode;
  try{
    const {ticket,options}=await postJSON(base+'/options',{},op.signal);
    if(page!==S.pg||op.signal.aborted)return;
    options.challenge=keyBytes(options.challenge);
    if(register)options.user.id=keyBytes(options.user.id);
    keyStatus(S.ar?'اتبع تعليمات جهازك.':'Suis les instructions de ton appareil.');
    const params={publicKey:options,signal:op.signal};
    const key=await (register?navigator.credentials.create(params):navigator.credentials.get(params));
    if(!key||page!==S.pg||op.signal.aborted)return;
    await postJSON(base+'/verify',{ticket,credential:keyPayload(key)},op.signal);
    if(register){
      keyOwners=[S.kid.id];draw();
      keyStatus(S.ar?'تم التفعيل.':'Clé activée. Tu peux l’utiliser dès la prochaine connexion.');
    }else{
      await loadClass(false);
      if(page===S.pg&&!op.signal.aborted)enterChild();
    }
  }catch(e){
    if(!op.signal.aborted&&page===S.pg)keyStatus(S.ar?'تعذر استخدام المفتاح. يمكنك الدخول بالاسم والرقم.':
      e.name==='NotAllowedError'?'Opération annulée ou clé indisponible. La connexion classique reste accessible.':
      e.name==='Error'?e.message:'Impossible d’utiliser cette clé. Essaie la connexion classique.');
  }finally{if(keyOperation===op)keyOperation=null}
}
async function revokeKey(index){
  const k=K[index];
  if(!confirm('Révoquer la clé de '+k.n+' et fermer toutes ses sessions ?'))return;
  try{
    await postJSON('/api/passkeys/revoke',{child:k.id});
    keyOwners=keyOwners.filter(id=>id!==k.id);draw();toast('Clé révoquée.');
  }catch(e){toast(e.message)}
}
document.addEventListener('keydown',event=>{
  if(S.pg!=='wel'||event.repeat||event.altKey||event.ctrlKey||event.metaKey)return;
  if(event.key==='Enter'&&event.target===document.body){event.preventDefault();useKey('login')}
});
let directory=null, editing=null;
const labelRole=role=>({
  teacher:S.ar?'الأستاذ':'Professeur',parent:S.ar?'ولي الأمر':'Parent',admin:S.ar?'الإدارة':'Administration'
})[role];

function adultDoors(){
  const choices=[
    ['parent','👪','Consulter les progrès de mes enfants','متابعة تقدم أطفالي'],
    ['teacher','📚','Gérer les cours et les élèves','إدارة الدروس والتلاميذ'],
    ['admin','⚙','Comptes et maintenance','الحسابات والصيانة']
  ];
  return `<main class="wrap"><h1>${S.ar?'فضاء الكبار':'Espace adulte'}</h1>
  <div class="g doors">${choices.map(([role,icon,fr,ar])=>`
    <button class="c metric" onclick="go('${role==='admin'?'pin':role}')">
    <span aria-hidden="true">${icon}</span><b>${labelRole(role)}</b><small>${S.ar?ar:fr}</small></button>`).join('')}</div></main>`;
}

function accountForm(role){
  return `<main class="wrap access"><form class="c" onsubmit="loginAccount(event,'${role}')">
    <h1>${labelRole(role)}</h1>
    <label>${t('Identifiant')}<input name="username" required autocomplete="username" dir="ltr" maxlength="80"></label>
    <label>${S.ar?'كلمة المرور (4 أرقام)':'Mot de passe (4 chiffres)'}<input type="password" name="password" required autocomplete="current-password" inputmode="numeric" pattern="[0-9]{4}" minlength="4" maxlength="4"></label>
    <p role="alert"></p><button type="submit">${t('Entrer')}</button>
  </form>
  <p><small>${S.ar?'إذا كان لديك رمز قديم، استعمل خيار نسيت كلمة المرور أو اتصل بالإدارة.':'Ancien mot de passe ? Utilise « Mot de passe oublié ? » ou contacte l’administration pour définir ton code à 4 chiffres.'}</small></p>
  <details class="c"><summary>${S.ar?'نسيت كلمة المرور؟':'Mot de passe oublié ?'}</summary>
    <form onsubmit="requestPassword(event,'${role}')">
      <p>${S.ar?'سنرسل الرمز إلى عنوان Gmail المسجل لدى الإدارة.':'Le code sera envoyé au Gmail enregistré par l’administration pour ce compte.'}</p>
      <label>${t('Identifiant')}<input name="recovery_username" required autocomplete="username" dir="ltr" minlength="3" maxlength="80" oninput="this.form.nextElementSibling.hidden=true"></label>
      <button type="submit" class="gh">${S.ar?'إرسال الرمز':'Recevoir un code'}</button>
      <p role="status"></p>
    </form>
    <form hidden onsubmit="resetPassword(event,'${role}')">
      <label>${S.ar?'رمز من ستة أرقام':'Code à 6 chiffres'}<input name="code" required inputmode="numeric" autocomplete="one-time-code" pattern="[0-9]{6}" maxlength="6"></label>
      <label>${S.ar?'كلمة مرور جديدة، 4 أرقام':'Nouveau mot de passe (4 chiffres)'}<input name="new_password" type="password" required autocomplete="new-password" inputmode="numeric" pattern="[0-9]{4}" minlength="4" maxlength="4"></label>
      <label>${S.ar?'تأكيد كلمة المرور':'Confirmer le mot de passe'}<input name="confirm" type="password" required autocomplete="new-password" inputmode="numeric" pattern="[0-9]{4}" minlength="4" maxlength="4"></label>
      <button type="submit">${S.ar?'حفظ':'Enregistrer le nouveau mot de passe'}</button>
      <p role="alert"></p>
    </form>
  </details></main>`;
}

async function requestPassword(event,role){
  event.preventDefault();
  const form=event.currentTarget,next=form.nextElementSibling,button=form.querySelector('button'),status=form.querySelector('p[role]');
  const username=form.elements.recovery_username.value.trim();
  button.disabled=true;
  try{
    await postJSON('/api/account/recover',{username,role});
    if(!form.isConnected||form.elements.recovery_username.value.trim()!==username)return;
    next.dataset.username=username;next.hidden=false;next.reset();next.querySelector('[role=alert]').textContent='';
    status.textContent=S.ar?'إذا كان الحساب مسجلا، سيصلك رمز صالح لعشر دقائق. انتظر دقيقة قبل إعادة الطلب.':'Si ce compte dispose d’un Gmail, un code valable 10 minutes sera envoyé. Attends une minute avant un nouvel envoi. Si rien n’arrive, contacte l’administration.';
    next.elements.code.focus();
  }catch(e){status.textContent=e.message}finally{button.disabled=false}
}

async function resetPassword(event,role){
  event.preventDefault();
  const form=event.currentTarget,fields=form.elements,button=form.querySelector('button'),error=form.querySelector('[role=alert]');
  if(fields.new_password.value!==fields.confirm.value){error.textContent=S.ar?'كلمتا المرور غير متطابقتين.':'Les mots de passe sont différents.';return}
  button.disabled=true;
  try{
    const username=form.dataset.username;
    await postJSON('/api/account/recover/verify',{username,role,code:fields.code.value,new_password:fields.new_password.value});
    if(!form.isConnected)return;
    draw();
    const login=$('.access form');
    login.elements.username.value=username;login.elements.password.focus();
    toast(S.ar?'تم تغيير كلمة المرور. يمكنك تسجيل الدخول.':'Mot de passe modifié. Tu peux te connecter.');
  }catch(e){error.textContent=e.message}finally{button.disabled=false}
}

async function loginAccount(event,role){
  event.preventDefault();
  const form=event.currentTarget, button=form.querySelector('button');
  button.disabled=true;
  try{
    const credentials=Object.fromEntries(new FormData(form));
    credentials.username=credentials.username.trim();
    if(!/^[0-9]{4}$/.test(credentials.password))throw Error('Le mot de passe doit contenir exactement 4 chiffres.');
    const auth=await postJSON('/api/account/login',{...credentials,role});
    if(!form.isConnected)return;
    await loadClass(auth.role==='teacher');
    if(!form.isConnected)return;
    S.role=auth.role;S.h=[];S.pg='dash';draw();pollInbox();
  }catch(e){form.querySelector('[role=alert]').textContent=e.message}
  finally{button.disabled=false}
}

async function reloadDirectory(){
  const data=await api('/api/accounts');
  if(S.role==='admin'){directory=data;draw()}
}
function editAccount(index){
  editing=index==null?null:directory.accounts[index];
  go('account');
}
function adminHome(){
  return `<main class="wrap"><div class="row"><h1 class="sp">Administration</h1>
    <button onclick="editAccount()">＋ Créer un compte</button></div>
    <section class="c"><div class="row"><h2 class="sp">Maintenance</h2>
    <button class="gh" onclick="reloadDirectory().catch(e=>toast(e.message))">Actualiser</button></div>
    <button class="mi" onclick="showConsumption()">Consommation IA</button>
    <dialog id="usage-dialog" class="course-dialog" aria-labelledby="usage-title">
      <div class="dialog-head"><h2 id="usage-title">Consommation IA</h2>
      <form method="dialog"><button class="gh" autofocus>Fermer</button></form></div>
      <div class="row"><label>Période <select id="usage-period" onchange="renderConsumption()">
      <option value="today">Aujourd’hui (UTC)</option><option value="cumulative">Depuis le début du suivi</option>
      </select></label><button class="gh" onclick="showConsumption()">Actualiser</button></div>
      <div id="usage-content" role="status"></div>
    </dialog>
    <p>Serveur et base accessibles · Sessions actives : ${directory.active}</p>
    <p>Si le code adulte a été partagé, change-le avant de créer les comptes.</p>${adultCodeSettings()}</section>
    ${adminPanel()}    <section class="c"><h2>Comptes (${directory.accounts.length})</h2>
    ${directory.accounts.map((a,i)=>`<article class="student row">
    <div class="sp"><b>${esc(a.username)}</b> · ${labelRole(a.role)}
    <div><small>${a.recovery_email?'Gmail de récupération · '+esc(a.recovery_email):'⚠ Gmail de récupération à renseigner'}</small></div>
    ${a.pin_ready?'':'<strong>Code à 4 chiffres à définir</strong>'}
    ${a.role==='parent'?`<div>${directory.children.filter(k=>a.children.includes(k.id)).map(k=>esc(k.n)).join(', ')||'Aucun enfant lié'}</div>`:''}</div>
    <button class="gh" onclick="editAccount(${i})">Modifier</button>
    <button class="pk" onclick="removeAccount(${i})">Révoquer</button></article>`).join('')||
    '<p>Crée un compte professeur. Le professeur ajoute les élèves dans son espace. Tu pourras ensuite relier les comptes parents à leurs enfants.</p>'}</section></main>`;
}
function editForm(){
  const parent=editing?.role==='parent';
  return `<main class="wrap access"><form class="c" onsubmit="saveAccount(event)">
    <h1>${editing?'Modifier le compte':'Créer un compte'}</h1>
    <label>Rôle<select name="profile" ${editing?'disabled':''} onchange="document.getElementById('links').hidden=this.value!=='parent'">
    <option value="teacher">Professeur</option><option value="parent" ${parent?'selected':''}>Parent</option></select></label>
    <label>Identifiant<input name="username" autocomplete="off" required pattern="[a-zA-Z0-9._@\\-]{3,80}" title="3 à 80 caractères sans espace ni accent" value="${esc(editing?.username||'')}" ${editing?'readonly':''}></label>
    <label>Gmail de récupération<input type="email" name="recovery_email" dir="ltr" required maxlength="254" autocomplete="off" value="${esc(editing?.recovery_email||'')}" placeholder="prenom.nom@gmail.com"></label>
    <small>Vérifie cette adresse avec le titulaire du compte. Elle recevra les codes de réinitialisation.</small>
    <label>${editing?.pin_ready?'Nouveau code à 4 chiffres (laisser vide pour conserver)':'Mot de passe (4 chiffres)'}<input name="password" type="password" inputmode="numeric" pattern="[0-9]{4}" minlength="4" maxlength="4" autocomplete="new-password" ${editing?.pin_ready?'':'required'}></label>
    <small>Une modification déconnecte ce compte.</small>
    <fieldset id="links" ${parent?'':'hidden'}><legend>Enfants autorisés</legend>
    ${directory.children.map(k=>`<label><input type="checkbox" name="child" value="${esc(k.id)}" ${editing?.children.includes(k.id)?'checked':''}> ${esc(k.n)} · ${esc(k.id)}</label>`).join('')||'Le professeur doit d’abord ajouter les élèves.'}</fieldset>
    <p role="alert"></p><button type="submit">Enregistrer</button></form></main>`;
}
async function saveAccount(event){
  event.preventDefault();
  const form=event.currentTarget,data=new FormData(form),role=editing?.role||data.get('profile');
  form.querySelector('button').disabled=true;
  try{
    const children=role==='parent'?data.getAll('child'):[];
    if(role==='parent'&&!children.length)throw Error('Sélectionne au moins un enfant.');
    await api('/api/accounts',{method:editing?'PUT':'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({username:data.get('username'),recovery_email:data.get('recovery_email').trim(),password:data.get('password'),role,children})});
    if(S.role!=='admin')return;
    editing=null;S.h=[];S.pg='dash';await reloadDirectory();toast('Compte enregistré.');
  }catch(e){form.querySelector('[role=alert]').textContent=e.message}
  finally{form.querySelector('button').disabled=false}
}
async function removeAccount(i){
  const username=directory.accounts[i].username;
  if(!confirm('Supprimer le compte '+username+', ses conversations et ses sessions ? Les élèves et cours sont conservés.'))return;
  try{await api('/api/accounts?username='+encodeURIComponent(username),{method:'DELETE'});await reloadDirectory()}
  catch(e){toast(e.message)}
}
K=[]; L=[];
function persist(){
  const snapshot=JSON.stringify({K,L,groups});
  pending++;
  saving=saving.then(async()=>{
    const result=await api('/api/class',{method:'PUT',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({...JSON.parse(snapshot),revision})});
    revision=result.revision;
    progress=result.progress||{};
    return true;
  }).catch(e=>{alert('Enregistrement impossible. '+e.message);return false})
    .finally(()=>pending--);
  return saving;
}
window.addEventListener('beforeunload',e=>{if(pending){e.preventDefault();e.returnValue=''}});
async function loadClass(adult){
  const data=await api('/api/class');
  progress=data.progress||{};groups=data.groups||[];
  keyOwners=data.keys||[];revision=data.revision;stats=data.stats;K=data.K;L=data.L;
  if(adult&&!revision){
    let previous;
    try{previous=JSON.parse(localStorage.nc2||'null')}catch{}
    if(previous && confirm('Importer les profils et cours de ce navigateur dans la classe partagée ?')){
      K=previous.K||[];L=previous.L||[];
      K.forEach(k=>k.h=handicaps(k));
      if(!await persist())throw Error('Import annulé. Les données locales restent disponibles.');
      if(confirm('Import terminé. Effacer la copie de ce navigateur ?'))localStorage.removeItem('nc2');
    }else if(confirm('Ajouter les '+samples.length+' cours de démonstration ? Les cours validés seront visibles par tous tes élèves.')){
      L=structuredClone(samples).map((l,i)=>({...l,id:Date.now()+i}));await persist();
    }
  }
}
function totals(rows){
  const count=rows.reduce((a,r)=>a+r.total,0),wins=rows.reduce((a,r)=>a+r.wins,0);
  return {count,wins,rate:count?Math.round(100*wins/count)+' %':'—'};
}
function dashboard(){
  const all=totals(stats),waiting=L.filter(l=>!l.ok).length;
  return `<main class="wrap">
  ${toolsBar()}
  <div class="row"><div class="sp"><small>EDUVIA / ESPACE PROFESSEUR</small><h1>Tableau de bord</h1></div>
  <button onclick="go('catalog')">Catalogue de cours</button>
  <button onclick="go('imp')">＋ Importer un cours</button></div>
  <div class="g">${[[K.length,'Élèves','kids'],[L.length-waiting,'Cours publiés','val'],[waiting,'À relire','val'],[all.rate,'Réussite aux quiz','report']].map(([v,label,page])=>`<button class="c metric" onclick="go('${page}')"><strong>${v}</strong>${label}</button>`).join('')}</div>
  <section class="c"><h2>Prochaine étape</h2>
  ${!K.length?'<p>Crée un profil puis transmets son identifiant à l’enfant.</p><button onclick="go(\'kids\')">Ajouter un élève</button>':waiting?'<p>Les brouillons restent invisibles aux enfants jusqu’à validation.</p><button onclick="go(\'val\')">Relire les cours</button>':'<p>Publie au moins deux cours pour activer le quiz de reconnaissance.</p><button onclick="go(\'val\')">Gérer les cours</button>'}
  </section>${report(false)}</main>`;
}
function report(full){
  if(full)return '<h2>'+(S.role==='parent'?'Progrès de mes enfants':'Bilan de classe')+'</h2>'+reports();
  return `<section class="c"><div class="row"><h2 class="sp">${S.role==='parent'?'Progrès de mes enfants':full?'Bilan de classe':'Suivi des élèves'}</h2>
  <button class="gh" onclick="refreshStats()">Actualiser</button>
  <button onclick="go('report')">Bilan détaillé</button></div>
  <p>Quiz de reconnaissance · ${new Date().toLocaleDateString('fr-FR')}</p>
  ${K.map(k=>{
    const rows=stats.filter(r=>r.child===k.id),s=totals(rows);
    return `<article class="student"><div class="row"><b class="sp">${esc(k.n)}</b><meter aria-label="Réussite" max="${s.count||1}" value="${s.wins}"></meter>${s.wins} / ${s.count} · ${s.rate}</div>
    ${full?rows.map(r=>`<p>${esc(L.find(l=>l.id===r.lesson)?.ti||'Cours retiré')} · ${r.wins}/${r.total} · ${new Date(r.last*1000).toLocaleDateString('fr-FR')}</p>`).join(''):''}</article>`
  }).join('')||'<p>Aucun élève inscrit.</p>'}</section>`;
}
async function refreshStats(){
  try{if(S.role==='parent')await loadClass(false);else{const data=await api('/api/class');stats=data.stats;progress=data.progress||{};keyOwners=data.keys||[]}draw()}catch(e){toast(e.message)}
}
function startQuiz(){
  if(L.length<2)return L[0]?.question?launchExercise(L[0]):toast('Aucun exercice disponible.');
  const lesson=L[Math.floor(Math.random()*L.length)];
  const others=L.filter(l=>l.ti!==lesson.ti);
  const local=others.filter(l=>l.l===lesson.l);
  const pool=local.length?local:others;
  const choices=[...new Set(pool.map(l=>l.ti))].sort(()=>Math.random()-.5).slice(0,2);
  if(!choices.length)return toast('Ajoute un autre titre pour jouer.');
  quiz={lesson,choices:[...choices,lesson.ti].sort(()=>Math.random()-.5)};
  if(S.pg==='quiz')draw();else go('quiz');if(autoVoice())quizAudio();
}
function exercise(){
  if(!quiz)return '';
  return `<main class="wrap"><div class="c"><h1>${esc(quiz.prompt||(S.ar?'ما عنوان الدرس؟':'Quel est le titre de ce cours ?'))}</h1>
  <p dir="auto">${quiz.prompt?'':esc(quiz.lesson.r)}</p>${hasH('deaf')?'':'<button class="gh" onclick="quizAudio()">▶ '+t('Écouter')+'</button>'} <button class="gh mic" onclick="recordVoice()">🎤 ${t('Parler')}</button></div>
  <div class="g">${quiz.choices.map((v,i)=>`<button dir="auto" ${quiz.result?'disabled':''} onclick="answerQuiz(${i})">${i+1}. ${esc(v)}</button>`).join('')}</div>
  ${quiz.result?`<div class="c" role="status">${quiz.result.correct?'⭐ '+(S.ar?'أحسنت':'Bravo !'):(S.ar?'الجواب الصحيح':'La bonne réponse est')} ${esc(quiz.result.title)}<p>${esc(quiz.result.explanation)}</p> <button onclick="nextQuiz()">${S.ar?'التالي':'Continuer'}</button></div>`:''}</main>`;
}
async function answerQuiz(i){
  const q=quiz;
  if(q.busy||q.result)return;
  q.busy=true;
  try{
    q.result=await postJSON('/api/practice',{id:q.lesson.id,answer:q.choices[i],exercise:!!q.prompt});
    if(q===quiz){await refreshStats();if(S.pg==='quiz'&&autoVoice())quizAudio()}
  }catch(e){toast(e.message)}finally{q.busy=false}
}
