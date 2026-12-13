function svConfirm(message,title='Confirmar ação'){
 if(document.querySelector('.sv-confirm[open]'))return Promise.resolve(false);
 const dialog=document.createElement('dialog');
 dialog.className='sv-confirm';
 dialog.setAttribute('aria-labelledby','sv-confirm-title');
 dialog.setAttribute('aria-describedby','sv-confirm-message');
 dialog.innerHTML='<form method="dialog"><h2 id="sv-confirm-title"></h2><p id="sv-confirm-message"></p><footer><button class="btn outline" value="cancel" autofocus>Cancelar</button><button class="btn primary" value="confirm">Confirmar</button></footer></form>';
 dialog.querySelector('h2').textContent=title;
 dialog.querySelector('p').textContent=message;
 document.body.append(dialog);
 return new Promise(resolve=>{
  dialog.addEventListener('close',()=>{const accepted=dialog.returnValue==='confirm';dialog.remove();resolve(accepted)},{once:true});
  dialog.showModal();
 });
}
