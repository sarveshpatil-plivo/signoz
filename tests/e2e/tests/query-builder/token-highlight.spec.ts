import { type Page } from '@playwright/test';

import { test, expect } from '../../fixtures/auth';

const DARK = {
	identifier: 'rgb(147, 157, 165)',
	operator: 'rgb(186, 142, 247)',
	property: 'rgb(255, 234, 107)',
	string: 'rgb(91, 236, 149)',
} as const;

const LIGHT = {
	identifier: 'rgb(0, 92, 197)',
	property: 'rgb(111, 66, 193)',
	string: 'rgb(3, 47, 98)',
} as const;

const LOGS_EXPLORER = '/logs/logs-explorer';
const EDITOR_CONTENT = '.query-where-clause-editor .cm-content';
const SPANS = '.query-where-clause-editor .cm-line span';

async function tokenColor(page: Page, text: string): Promise<string | null> {
	return page.evaluate(
		({ selector, target }) => {
			const el = Array.from(
				document.querySelectorAll<HTMLSpanElement>(selector),
			).find((s) => s.textContent === target);
			return el ? window.getComputedStyle(el).color : null;
		},
		{ selector: SPANS, target: text },
	);
}

async function typeExpression(page: Page, expr: string): Promise<void> {
	const editor = page.locator(EDITOR_CONTENT).first();
	await editor.waitFor({ state: 'visible', timeout: 15_000 });
	await editor.click();
	await page.keyboard.press('Control+a');
	await page.keyboard.press('Delete');
	await page.keyboard.type(expr);
	await page.waitForTimeout(300);
}

test.describe('QueryBuilder token highlighting — dark mode (copilot theme)', () => {
	test('TC-01 k8s.namespace.name — each segment gets its own color', async ({
		authedPage: page,
	}) => {
		await page.goto(LOGS_EXPLORER);
		await typeExpression(page, 'k8s.namespace.name');

		expect(await tokenColor(page, 'k8s')).toBe(DARK.identifier);
		expect(await tokenColor(page, '.')).toBe(DARK.operator);
		expect(await tokenColor(page, 'namespace')).toBe(DARK.property);
		expect(await tokenColor(page, 'name')).toBe(DARK.property);
	});

	test("TC-02 ['value', 'value'] — string tokens have native copilot color, not foreground override", async ({
		authedPage: page,
	}) => {
		await page.goto(LOGS_EXPLORER);
		await typeExpression(page, "['value', 'value']");

		// Both 'value' spans must be the copilot string green.
		// Regression: SCSS had `.ͼ1a { color: var(--query-builder-v2-color) }` which
		// collapsed string color to rgb(173, 180, 194) — the l2-foreground value.
		const allStringColors: string[] = await page.evaluate(
			({ selector, text }) =>
				Array.from(document.querySelectorAll<HTMLSpanElement>(selector))
					.filter((el) => el.textContent === text)
					.map((el) => window.getComputedStyle(el).color),
			{ selector: SPANS, text: "'value'" },
		);

		expect(allStringColors.length).toBe(2);
		for (const color of allStringColors) {
			expect(color).toBe(DARK.string);
		}
	});
});

test.describe('QueryBuilder token highlighting — light mode (githubLight theme)', () => {
	test.use({
		// Force light mode via localStorage before each test in this describe block.
		// The app reads THEME from localStorage on mount; addInitScript runs before
		// page scripts so the key is set before the React tree initialises.
		storageState: undefined, // let authedPage handle auth; we add the script below
	});

	test('TC-03 k8s.namespace.name — each segment gets its own color', async ({
		authedPage: page,
	}) => {
		await page.addInitScript(() => localStorage.setItem('THEME', 'light'));
		await page.goto(LOGS_EXPLORER);
		await typeExpression(page, 'k8s.namespace.name');

		// In githubLight, the dot (operator) hashes to the same class as identifier.
		expect(await tokenColor(page, 'k8s')).toBe(LIGHT.identifier);
		expect(await tokenColor(page, '.')).toBe(LIGHT.identifier);
		expect(await tokenColor(page, 'namespace')).toBe(LIGHT.property);
		expect(await tokenColor(page, 'name')).toBe(LIGHT.property);
	});

	test("TC-04 ['value', 'value'] — string tokens have native githubLight color", async ({
		authedPage: page,
	}) => {
		await page.addInitScript(() => localStorage.setItem('THEME', 'light'));
		await page.goto(LOGS_EXPLORER);
		await typeExpression(page, "['value', 'value']");

		const allStringColors: string[] = await page.evaluate(
			({ selector, text }) =>
				Array.from(document.querySelectorAll<HTMLSpanElement>(selector))
					.filter((el) => el.textContent === text)
					.map((el) => window.getComputedStyle(el).color),
			{ selector: SPANS, text: "'value'" },
		);

		expect(allStringColors.length).toBeGreaterThanOrEqual(1);
		for (const color of allStringColors) {
			expect(color).toBe(LIGHT.string);
		}
	});
});
