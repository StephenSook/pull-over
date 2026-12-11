import '@fontsource/barlow-condensed/800.css';
import '@fontsource-variable/inter-tight/wght.css';
import '@fontsource/caveat/700.css';
import 'lenis/dist/lenis.css';
import './styles/site.css';
import './styles/evidence.css';
import './styles/how.css';
import { startChrome } from './motion/chrome';

const page = document.body.dataset.page;

// The share picture is a bare page: no header, no curtain, no motion.
if (page === 'og') {
  void import('./pages/og').then((m) => m.startOg());
} else {
  const chrome = startChrome();
  switch (page) {
    case 'home':
      void import('./pages/home').then((m) => m.startHome(chrome));
      break;
    case 'judge':
      void import('./pages/judge').then((m) => m.startJudge());
      break;
    case 'evidence':
      void import('./pages/evidence').then((m) => m.startEvidence(chrome));
      break;
    case 'how':
      void import('./pages/how').then((m) => {
        m.startHow();
        chrome.refresh();
      });
      break;
    case 'app':
      void import('./pages/app').then((m) => {
        m.startApp();
        chrome.refresh();
      });
      break;
  }
}
