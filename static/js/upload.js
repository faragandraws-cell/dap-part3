(() => {
  const drop = document.getElementById('drop');
  const input = document.getElementById('file');
  const name = document.getElementById('file-name');
  const button = document.getElementById('upload-btn');
  const show = () => {
    const file = input.files[0];
    name.textContent = file ? `${file.name} (${(file.size / 1048576).toFixed(1)} MB)` : '';
    button.disabled = !file;
  };
  input.addEventListener('change', show);
  ['dragenter', 'dragover'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.add('over'); }));
  ['dragleave', 'drop'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.remove('over'); }));
  drop.addEventListener('drop', e => { input.files = e.dataTransfer.files; show(); });
  drop.addEventListener('submit', () => { button.disabled = true; button.textContent = 'Loading…'; });
})();
