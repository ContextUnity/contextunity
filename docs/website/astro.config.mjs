import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';

export default defineConfig({
	site: 'https://contextunity.com',
	integrations: [
		starlight({
			title: 'ContextUnity Ecosystem',
			description: 'The Unified Architecture for Context-Aware AI Systems',
			logo: {
				src: './src/assets/core-image.jpg',
				replacesTitle: false,
			},
			social: {
				github: 'https://github.com/ContextUnity',
			},
			customCss: [
				'./src/styles/custom.css',
			],
			head: [
				{
					tag: 'link',
					attrs: {
						rel: 'preconnect',
						href: 'https://fonts.googleapis.com',
					},
				},
				{
					tag: 'link',
					attrs: {
						rel: 'preconnect',
						href: 'https://fonts.gstatic.com',
						crossorigin: true,
					},
				},
				{
					tag: 'link',
					attrs: {
						rel: 'stylesheet',
						href: 'https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap',
					},
				},
			],
			sidebar: [
				{
					label: 'Welcome',
					link: '/',
				},
				{
					label: 'Open Source Foundations',
					items: [
						{ label: 'ContextCore', autogenerate: { directory: 'core' } },
						{ label: 'ContextRouter', autogenerate: { directory: 'router' } },
						{ label: 'ContextBrain', autogenerate: { directory: 'brain' } },
						{ label: 'ContextWorker', autogenerate: { directory: 'worker' } },
					],
				},
				{
					label: 'Enterprise Services (Paid)',
					items: [
						{ label: 'ContextShield', autogenerate: { directory: 'shield' } },
						{ label: 'ContextZero', autogenerate: { directory: 'zero' } },
						{ label: 'ContextCommerce', autogenerate: { directory: 'commerce' } },
						{ label: 'ContextView', autogenerate: { directory: 'view' } },
					],
				},
				{
					label: 'Other Projects',
					items: [
						{ label: 'ContextSpatial', autogenerate: { directory: 'spatial' } },
						{ label: 'ContextWorkshop', autogenerate: { directory: 'workshop' } },
						{ label: 'Unity Integrations', autogenerate: { directory: 'unity' } },
					],
				}
			],
		}),
	],
});
