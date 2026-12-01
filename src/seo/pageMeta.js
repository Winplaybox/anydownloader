import { pagesConfig } from '../data/pagesConfig.js';
import { TOOL_ROUTES } from '../data/toolRoutes.js';
import { TRANSCRIBE_TOOLS } from '../data/transcribeTools.js';

export const SITE = 'https://ovd.winplaybox.in';

const STATIC_META = {
  '/': {
    title: 'OVD - Free Video & Photo Downloader for YouTube, Instagram, TikTok, X and More',
    description: 'Paste a link and save videos, reels, shorts and photos from YouTube, Instagram, TikTok, Facebook, X (Twitter), Pinterest and Reddit. Free, no sign-up, works on phone and desktop.',
  },
  '/ai-video-editor': {
    title: 'Free AI Video Editor - Voiceover, Auto Captions, Title and Tags | OVD',
    description: 'Upload a clip and get an AI voiceover, word-by-word captions, mastered audio and a ready YouTube title, description and tags. Free, 2 videos a day.',
  },
  '/pricing': { title: 'Plans & Pricing — AI Video Editor (480p to 8K) | OVD', description: 'Compare OVD AI Video Editor plans, render credits and video export options.', noindex: true },
  '/payment/success': { title: 'Payment Successful — Plan Activated | OVD', description: 'View your OVD plan confirmation and return to the AI Video Editor.', noindex: true },
  '/login': { title: 'Sign In — OVD & WinPlayBox', description: 'Sign in to access your OVD AI Video Editor account and render credits.', noindex: true },
  '/signup': { title: 'Create Account (+5 Free Credits) — OVD & WinPlayBox', description: 'Create an OVD account to use the AI Video Editor and manage your render credits.', noindex: true },
  '/youtube-subscribe-link-generator': {
    title: 'YouTube Subscribe Link Generator (Auto Subscribe Popup) - Free | OVD',
    description: 'Create a YouTube auto-subscribe link that opens the Subscribe popup instantly. Free sub_confirmation link, QR code and HTML button for any channel - no login.',
  },
  '/blog': {
    title: 'Blog - Guides for Saving Videos and Photos | OVD',
    description: 'Practical guides on saving videos, reels and photos from social media, with tips for quality, formats and devices.',
  },
  '/updates': { title: 'Updates and Changelog | OVD', description: 'The latest features, fixes and improvements to OVD.' },
  '/extension': { title: 'OVD Chrome Extension - One-Click Downloads | OVD', description: 'Install the OVD browser extension to save videos and photos right from the page you are watching.' },
  '/contact': { title: 'Contact OVD Support', description: 'Questions, bug reports or takedown requests - contact the OVD team.' },
  '/privacy': { title: 'Privacy Policy | OVD', description: 'How OVD handles your data: no accounts, no stored media.' },
  '/terms': { title: 'Terms of Service | OVD', description: 'The rules for using OVD.' },
  '/dmca': { title: 'DMCA and Security | OVD', description: 'Report copyright concerns or security issues with OVD.' },
  '/ovd-admin': { title: 'OVD Admin', description: 'Private dashboard.', noindex: true },
};

const DASHBOARD_TITLES = {
  '/dashboard': 'Creator Dashboard',
  '/dashboard/overview': 'Creator Dashboard',
  '/dashboard/usage': 'Credit Usage',
  '/dashboard/renders': 'Render History',
  '/dashboard/billing': 'Billing',
  '/dashboard/credits': 'Buy Credits',
  '/ovd-admin/billing': 'Billing Operations',
  '/ovd-admin/billing/plans': 'Plans & Prices',
  '/ovd-admin/billing/users': 'Users & Credit Grants',
  '/ovd-admin/billing/payments': 'Payments',
  '/ovd-admin/billing/voices': 'Voices',
  '/ovd-admin/billing/audit': 'Billing Audit',
};

function clip(text, max = 158) {
  const t = String(text || '').replace(/\s+/g, ' ').trim();
  if (t.length <= max) return t;
  const cut = t.slice(0, max);
  return cut.slice(0, Math.max(cut.lastIndexOf(' '), 100)).replace(/[,;:.-]+$/, '') + '.';
}

export function getPageMeta(pathname) {
  const clean = pathname.toLowerCase().replace(/\/+$/, '') || '/';
  const tool = TOOL_ROUTES.find((route) => route.path === clean);
  if (tool) {
    const cfg = pagesConfig[tool.key] || {};
    const name = cfg.title || 'Video Downloader';
    return {
      title: `${name} - Free, No Sign-up | OVD`,
      description: clip(cfg.guideIntro || `Download videos and photos with ${name}. Free, fast, no sign-up.`),
      canonical: SITE + (tool.canonical || tool.path),
      tool,
      cfg,
    };
  }
  const voice = TRANSCRIBE_TOOLS.find((t) => t.path === clean);
  if (voice) return { title: `${voice.title} | OVD`, description: clip(voice.intro), canonical: SITE + voice.path };
  if (Object.hasOwn(STATIC_META, clean)) return { ...STATIC_META[clean], canonical: SITE + clean };
  if (Object.hasOwn(DASHBOARD_TITLES, clean)) return {
    title: `${DASHBOARD_TITLES[clean]} | OVD`,
    description: 'Private OVD workspace.',
    noindex: true,
    canonical: SITE + clean,
  };
  return {
    title: 'Page not found | OVD',
    description: 'This page does not exist. Paste a link on the OVD home page to download videos and photos.',
    noindex: true,
  };
}
