import { useEffect } from 'react';
import { useLocation } from 'react-router-dom';
import { getPageMeta, SITE } from './pageMeta.js';

const SOCIAL_IMAGE = SITE + '/og-image.png';

function setHeadTag(tag, key, name, attr, value) {
  let el = document.head.querySelector(`${tag}[${key}="${name}"]`);
  if (value == null) {
    el?.remove();
    return;
  }
  if (!el) {
    el = document.createElement(tag);
    el.setAttribute(key, name);
    document.head.appendChild(el);
  }
  el.setAttribute(attr, value);
}

function setLd(id, json) {
  let el = document.getElementById(id);
  if (!json) { if (el) el.remove(); return; }
  if (!el) {
    el = document.createElement('script');
    el.type = 'application/ld+json';
    el.id = id;
    document.head.appendChild(el);
  }
  el.textContent = JSON.stringify(json);
}

export default function SEOHead() {
  const { pathname } = useLocation();

  useEffect(() => {
    const m = getPageMeta(pathname);

    document.title = m.title;
    setHeadTag('meta', 'name', 'title', 'content', m.title);
    setHeadTag('meta', 'name', 'description', 'content', m.description);
    setHeadTag('meta', 'name', 'robots', 'content', m.noindex
      ? 'noindex, follow'
      : 'index, follow, max-image-preview:large, max-snippet:-1, max-video-preview:-1');
    setHeadTag('link', 'rel', 'canonical', 'href', m.canonical);
    setHeadTag('meta', 'property', 'og:type', 'content', 'website');
    setHeadTag('meta', 'name', 'twitter:card', 'content', 'summary_large_image');
    const social = { title: m.title, description: m.description, url: m.canonical, image: SOCIAL_IMAGE };
    for (const [key, value] of Object.entries(social)) {
      setHeadTag('meta', 'property', `og:${key}`, 'content', value);
      setHeadTag('meta', 'name', `twitter:${key}`, 'content', value);
    }

    // Page-level structured data (the site-wide Organization / WebApplication block lives in index.html)
    if (m.tool) {
      const faqs = (m.cfg.faqs || []).slice(0, 8);
      const graph = [
        {
          '@type': 'BreadcrumbList',
          itemListElement: [
            { '@type': 'ListItem', position: 1, name: 'Home', item: SITE + '/' },
            { '@type': 'ListItem', position: 2, name: m.cfg.title || 'Downloader', item: m.canonical },
          ],
        },
        {
          '@type': 'HowTo',
          name: m.cfg.guideTitle || `How to use ${m.cfg.title}`,
          step: [
            { '@type': 'HowToStep', name: 'Copy the link', text: 'Open the post or video and copy its link.' },
            { '@type': 'HowToStep', name: 'Paste it in OVD', text: 'Paste the link in the box at the top of this page.' },
            { '@type': 'HowToStep', name: 'Choose a quality and download', text: 'Pick the quality you want and tap Download.' },
          ],
        },
      ];
      if (faqs.length) {
        graph.push({
          '@type': 'FAQPage',
          mainEntity: faqs.map((f) => ({ '@type': 'Question', name: f.q, acceptedAnswer: { '@type': 'Answer', text: f.a } })),
        });
      }
      setLd('ld-page', { '@context': 'https://schema.org', '@graph': graph });
    } else if (m.canonical === SITE + '/') {
      setLd('ld-page', {
        '@context': 'https://schema.org',
        '@graph': [{
          '@type': 'FAQPage',
          mainEntity: HOME_FAQS.map((f) => ({ '@type': 'Question', name: f.q, acceptedAnswer: { '@type': 'Answer', text: f.a } })),
        }],
      });
    } else {
      setLd('ld-page', null);
    }
  }, [pathname]);

  return null;
}

export const HOME_FAQS = [
  { q: 'Which platforms does OVD support?', a: 'OVD works with public videos, reels, shorts and photos from YouTube, Instagram, TikTok, Facebook, X (Twitter), Pinterest, Reddit, Threads and many other websites.' },
  { q: 'Is OVD free? Do I need an account?', a: 'Yes, it is free and there is no sign-up. Paste a link, choose a quality and download.' },
  { q: 'Can I download Instagram carousels and multi-photo posts?', a: 'Yes. Every photo or video in a public carousel is listed separately, and you can download them all as one ZIP.' },
  { q: 'Can I save private or age-restricted videos?', a: 'No. OVD only works with public posts. Private, login-only or DRM-protected content cannot be downloaded.' },
  { q: 'Which video quality will I get?', a: 'OVD lists every quality the source offers, up to 1080p for YouTube, and marks which ones include sound.' },
  { q: 'Does it work on my phone?', a: 'Yes. Paste the link in any mobile browser. Saved files go to your Downloads folder or your Files app.' },
];
