# ContextUnity Landing Page

Simple Astro landing page for contextunity.com with mindmap visualization and contact form.

## Development

```bash
npm install
npm run dev
```

## Build

```bash
npm run build
```

## Deployment

Deploy to Cloudflare Pages:

1. Connect repository to Cloudflare Pages
2. Set build command: `npm run build`
3. Set output directory: `dist`
4. Set root directory: `/`

## Form Configuration

Update the form action URL in `src/pages/index.astro` with your Formspree form ID:

```html
<form action="https://formspree.io/f/YOUR_FORM_ID" method="POST">
```

## Mindmap Status

- **Active (highlighted)**: ContextCore, ContextRouter, ContextBrain, ContextCommerce
- **Inactive (gray)**: ContextWorker, ContextZero, ContextView, ContextSpatial, ContextShield, ContextWorkshop
