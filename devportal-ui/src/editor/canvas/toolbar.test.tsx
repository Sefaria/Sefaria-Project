import '../test/dom';
import type { Editor } from '@tiptap/core';
import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { parseMarkdown } from '../markdown/parse';
import { serializeMarkdown } from '../markdown/serialize';
import { Canvas } from './Canvas';

async function renderCanvas(md: string) {
  let editor: Editor | undefined;
  const view = render(<Canvas content={parseMarkdown(md)} label="Body" onReady={(e) => (editor = e)} />);
  await act(async () => {});
  return { view, editor: editor! };
}

describe('the formatting toolbar', () => {
  it('turns the current line into a heading with the text style picker', async () => {
    const { editor } = await renderCanvas('Intro.\n');
    await act(async () => {
      editor.commands.focus('end');
    });
    const toolbar = screen.getByRole('toolbar', { name: 'Formatting' });
    await userEvent.selectOptions(within(toolbar).getByLabelText('Text style'), 'Heading 2');
    expect(serializeMarkdown(editor.state.doc)).toBe('## Intro.\n');
  });

  it('adds a link to the selected text through a dialog', async () => {
    const { editor } = await renderCanvas('Read the docs.\n');
    await act(async () => {
      editor.commands.setTextSelection({ from: 10, to: 14 });
    });
    const toolbar = screen.getByRole('toolbar', { name: 'Formatting' });
    await userEvent.click(within(toolbar).getByRole('button', { name: 'Link' }));
    const dialog = screen.getByRole('dialog', { name: 'Add a link' });
    await userEvent.type(within(dialog).getByLabelText('Link address'), 'https://sefaria.org');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Add link' }));
    expect(serializeMarkdown(editor.state.doc)).toBe('Read the [docs](https://sefaria.org).\n');
  });

  it('Insert opens the block menu on a new line', async () => {
    const { editor } = await renderCanvas('Intro.\n');
    await act(async () => {
      editor.commands.focus('end');
    });
    await userEvent.click(screen.getByRole('button', { name: 'Insert' }));
    expect(await screen.findByRole('listbox', { name: 'Insert a block' })).toBeInTheDocument();
    expect(editor.state.doc.childCount).toBe(2);
  });
});
