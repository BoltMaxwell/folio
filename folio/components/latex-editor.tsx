'use client';

import { useEffect, useEffectEvent, useRef } from 'react';
import { basicSetup } from 'codemirror';
import { Compartment, EditorState } from '@codemirror/state';
import { EditorView, keymap } from '@codemirror/view';
import { indentWithTab } from '@codemirror/commands';
import { HighlightStyle, StreamLanguage, syntaxHighlighting } from '@codemirror/language';
import { stex } from '@codemirror/legacy-modes/mode/stex';
import { tags } from '@lezer/highlight';

export function LatexEditor({ path, content, disabled, dark, jump, onChange, onCursor, onSelection }: {
  path: string; content: string; disabled: boolean; dark: boolean;
  jump: { line: number; token: number } | null;
  onChange: (text: string) => void; onCursor: (line: number, column: number) => void;
  onSelection?: (selection: {from: number; to: number; text: string}) => void;
}) {
  const host = useRef<HTMLDivElement>(null);
  const view = useRef<EditorView | null>(null);
  const currentPath = useRef('');
  const states = useRef(new Map<string, EditorState>());
  const appearance = useRef(new Compartment());
  const writable = useRef(new Compartment());
  const change = useEffectEvent(onChange);
  const cursor = useEffectEvent(onCursor);
  const select = useEffectEvent((value: {from: number; to: number; text: string}) => onSelection?.(value));
  const getState = useEffectEvent(() => EditorState.create({ doc: content, extensions: [
    basicSetup, EditorView.lineWrapping, keymap.of([indentWithTab]), StreamLanguage.define(stex),
    syntaxHighlighting(HighlightStyle.define([
      { tag: tags.keyword, color: 'var(--syntax-keyword)' }, { tag: tags.name, color: 'var(--syntax-name)' },
      { tag: tags.comment, color: 'var(--syntax-comment)', fontStyle: 'italic' },
      { tag: tags.string, color: 'var(--syntax-string)' }, { tag: tags.number, color: 'var(--syntax-number)' },
      { tag: tags.brace, color: 'var(--ink)' }, { tag: tags.operator, color: 'var(--syntax-keyword)' },
    ])),
    appearance.current.of(EditorView.theme({}, { dark })),
    writable.current.of([EditorState.readOnly.of(disabled), EditorView.editable.of(!disabled)]),
    EditorView.contentAttributes.of({ 'aria-label': 'LaTeX source editor', spellcheck: 'false' }),
    EditorView.updateListener.of(update => {
      if (update.docChanged) change(update.state.doc.toString());
      if (update.selectionSet || update.docChanged) {
        const position = update.state.selection.main.head;
        const line = update.state.doc.lineAt(position);
        cursor(line.number, position - line.from + 1);
        const {from, to} = update.state.selection.main;
        select({from, to, text: update.state.sliceDoc(from, to)});
      }
    }),
  ] }));
  useEffect(() => {
    if (!host.current) return;
    const editor = new EditorView({ state: getState(), parent: host.current });
    view.current = editor; currentPath.current = path;
    return () => { editor.destroy(); view.current = null; };
  }, []);
  useEffect(() => {
    const editor = view.current;
    if (!editor) return;
    if (currentPath.current !== path) {
      states.current.set(currentPath.current, editor.state);
      editor.setState(states.current.get(path) || getState());
      currentPath.current = path;
    }
    if (editor.state.doc.toString() !== content) {
      editor.dispatch({ changes: { from: 0, to: editor.state.doc.length, insert: content } });
    }
  }, [content, path]);
  useEffect(() => {
    view.current?.dispatch({ effects: [
      appearance.current.reconfigure(EditorView.theme({}, { dark })),
      writable.current.reconfigure([EditorState.readOnly.of(disabled), EditorView.editable.of(!disabled)]),
    ] });
  }, [dark, disabled, path]);
  useEffect(() => {
    const editor = view.current;
    if (!editor || !jump) return;
    const line = editor.state.doc.line(Math.max(1, Math.min(editor.state.doc.lines, jump.line)));
    editor.dispatch({ selection: { anchor: line.from, head: line.to }, effects: EditorView.scrollIntoView(line.from, { y: 'center' }) });
    editor.focus();
  }, [jump, path]);
  return <div className="code-host" ref={host} />;
}
