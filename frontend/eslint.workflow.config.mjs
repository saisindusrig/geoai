// Source-only workflow lint: do not follow engineering-panel JSON imports.
import parser from '@typescript-eslint/parser';
import ts from '@typescript-eslint/eslint-plugin';
import hooks from 'eslint-plugin-react-hooks';
const config=[{files:['**/*.ts','**/*.tsx'],languageOptions:{parser,parserOptions:{ecmaVersion:'latest',sourceType:'module',ecmaFeatures:{jsx:true}}},plugins:{'@typescript-eslint':ts,'react-hooks':hooks},rules:{
  'react-hooks/rules-of-hooks':'error',
  'react-hooks/exhaustive-deps':'error',
  '@typescript-eslint/no-unused-vars':['error',{argsIgnorePattern:'^_',varsIgnorePattern:'^_'}],
  '@typescript-eslint/no-explicit-any':'error',
}}];
export default config;
