import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';

export default defineConfig({
	site: 'https://contextunity.com',
	integrations: [
		starlight({
			title: 'ContextUnity',
			description: 'Modular AI Infrastructure — Agents, Memory, Workflows',
			logo: {
				src: './src/assets/contextunity.jpg',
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
					label: 'Getting Started',
					items: [
						{ label: 'Overview', link: '/' },
						{ label: 'Architecture', link: '/architecture/' },
						{ label: 'Quick Start', link: '/quickstart/' },
						{ label: 'Project Integration', link: '/projects/' },
					],
				},
				{
					label: 'Core Concepts',
					items: [
						{ label: 'Glossary', link: '/concepts/glossary/' },
						{ label: 'ContextUnit Protocol', link: '/concepts/contextunit/' },
						{ label: 'ContextToken Security', link: '/concepts/contexttoken/' },
						{ label: 'gRPC Contracts', link: '/concepts/grpc/' },
					],
				},
				{
					label: 'The Kernel (ContextCore)',
					collapsed: true,
					items: [
						{ label: 'Overview', link: '/core/' },
						{ label: 'SDK Reference', link: '/core/sdk/' },
						{ label: 'BrainClient SDK', link: '/core/brain-client/' },
						{ label: 'gRPC Contracts', link: '/core/grpc-contracts/' },
						{ label: 'Permissions', link: '/core/permissions/' },
						{ label: 'Project Registry & Discovery', link: '/core/discovery/' },
						{ label: 'Security Integration', link: '/core/security/' },
						{ label: 'Security Scope', link: '/core/security-scope/' },
						{ label: 'Configuration', link: '/core/configuration/' },
					],
				},
				{
					label: 'The Cognitive Engine (Router)',
					collapsed: true,
					items: [
						{ label: 'Overview', link: '/router/' },
						{ label: 'Agent Orchestration', link: '/router/agents/' },
						{ label: 'Model Registry & Providers', link: '/router/models/' },
						{ label: 'Dispatcher & Security', link: '/router/dispatcher/' },
						{ label: 'Security Architecture', link: '/router/security/' },
						{ label: 'Tool System', link: '/router/tools/' },
						{ label: 'Federated BiDi Execution', link: '/router/bidi-execution/' },
						{ label: 'YAML Declarative Plugins', link: '/router/yaml-plugins/' },
						{ label: 'Cortex Pipeline', link: '/router/cortex/' },
						{ label: 'Configuration', link: '/router/configuration/' },
					],
				},
				{
					label: 'The Memory Engine (Brain)',
					collapsed: true,
					items: [
						{ label: 'Overview', link: '/brain/' },
						{ label: 'Vector & Knowledge Store', link: '/brain/knowledge/' },
						{ label: 'Episodic Memory', link: '/brain/memory/' },
						{ label: 'Taxonomy & Ontology', link: '/brain/taxonomy/' },
						{ label: 'Hybrid RAG Pipeline', link: '/brain/rag/' },
						{ label: 'NLP Enrichment', link: '/brain/nlp/' },
						{ label: 'Security & Authorization', link: '/brain/security/' },
						{ label: 'Configuration', link: '/brain/configuration/' },
					],
				},
				{
					label: 'The Execution Engine (Worker)',
					collapsed: true,
					items: [
						{ label: 'Overview', link: '/worker/' },
						{ label: 'Temporal Workflows', link: '/worker/workflows/' },
						{ label: 'Background Agents', link: '/worker/agents/' },
						{ label: 'Scheduled Jobs', link: '/worker/schedules/' },
						{ label: 'Configuration', link: '/worker/configuration/' },
					],
				},
				{
					label: 'Security & Privacy',
					collapsed: true,
					badge: { text: 'Enterprise', variant: 'caution' },
					items: [
						{ label: 'ContextShield (Firewall)', link: '/shield/' },
						{ label: 'ContextZero (Anonymization)', link: '/zero/' },
					],
				},
				{
					label: 'Observability',
					collapsed: true,
					badge: { text: 'Enterprise', variant: 'caution' },
					items: [
						{ label: 'ContextView (Admin Dashboard)', link: '/view/' },
					],
				},
				{
					label: 'Application Platforms',
					collapsed: true,
					badge: { text: 'Enterprise', variant: 'caution' },
					items: [
						{
							label: 'ContextCommerce (PIM)',
							items: [
								{ label: 'Overview', link: '/extensions/commerce/' },
								{ label: 'Gardener (Normalization)', link: '/extensions/commerce/gardener/' },
								{ label: 'Matcher (Product Linking)', link: '/extensions/commerce/matcher/' },
								{ label: 'Enrichment (AI Content)', link: '/extensions/commerce/enrichment/' },
							],
						},
						{ label: 'ContextRAG (Chat Gateway)', link: '/extensions/rag/' },
						{ label: 'ContextSpatial (Geospatial)', link: '/roadmap/spatial/' },
					],
				},
				{
					label: 'Infrastructure & Operations',
					collapsed: true,
					items: [
						{ label: 'Deployment Guide', link: '/infra/deployment/' },
						{ label: 'Systemd Ansible Deployment', link: '/infra/systemd/' },
						{ label: 'Infrastructure Services', link: '/infra/services/' },
						{ label: 'ContextWorkshop (CI/CD)', link: '/roadmap/workshop/' },
					],
				},
			],
		}),
	],
});
