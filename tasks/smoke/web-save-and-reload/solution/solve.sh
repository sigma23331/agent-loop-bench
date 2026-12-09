#!/usr/bin/env bash
set -eu

cat > /app/app.js <<'JS'
const note = document.querySelector('#note');
const status = document.querySelector('#save-status');
const form = document.querySelector('#note-form');

note.value = localStorage.getItem('local-note') ?? '';

form.addEventListener('submit', (event) => {
  event.preventDefault();
  localStorage.setItem('local-note', note.value);
  status.textContent = 'Saved';
});
JS
