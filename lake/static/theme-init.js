try {
  const saved = localStorage.getItem('lake-theme');
  const theme = saved || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
  document.documentElement.dataset.theme = theme;
  const motion = localStorage.getItem('lake-motion');
  if (motion === 'reduced' || (!motion && matchMedia('(prefers-reduced-motion: reduce)').matches)) {
    document.documentElement.dataset.motion = 'reduced';
  }
} catch (_) {}
