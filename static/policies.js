'use strict';

(() => {
  const policy = document.getElementById('policy');
  const title = document.getElementById('policyTitle');
  const body = document.getElementById('policyText');
  const links = [...document.querySelectorAll('#policies a')];
  const activeLink = () => links.find(link => link.hash === location.hash);

  function showPolicy() {
    const link = activeLink();
    if (!link) {
      if (policy.open) policy.close();
      return;
    }
    const template = document.getElementById('text-' + link.hash.slice(1));
    title.textContent = link.textContent;
    body.replaceChildren(template.content.cloneNode(true),
                         document.getElementById('legalContact').content.cloneNode(true));
    if (!policy.open) policy.showModal();
    title.focus();
    body.scrollTop = 0;
  }

  // Let the browser handle Escape and focus trapping, keeping editor shortcuts inactive.
  policy.addEventListener('keydown', event => event.stopPropagation());
  document.getElementById('policyClose').onclick = () => policy.close();
  policy.addEventListener('click', event => {
    if (event.target !== policy) return;
    const box = policy.getBoundingClientRect();
    if (event.clientX < box.left || event.clientX > box.right ||
        event.clientY < box.top || event.clientY > box.bottom) policy.close();
  });
  policy.addEventListener('close', () => {
    if (!policy.open && activeLink()) {
      history.replaceState(history.state, '', location.pathname + location.search);
    }
  });
  window.addEventListener('hashchange', showPolicy);
  showPolicy();
})();
