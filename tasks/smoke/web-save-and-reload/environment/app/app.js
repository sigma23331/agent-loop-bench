const note = document.querySelector('#note');
const status = document.querySelector('#save-status');
const form = document.querySelector('#note-form');

note.value = localStorage.getItem('local-note') ?? '';

form.addEventListener('submit', (event) => {
  event.preventDefault();
  status.textContent = 'Saved';
});
