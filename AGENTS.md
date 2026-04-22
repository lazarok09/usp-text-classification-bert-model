# Instruções para agentes (este repositório)

Regras aprendidas com revisões do TCC e do fluxo `docs/tcc_final_completo.md` → `docs/tcc_final_completo.docx`. Seguir ao editar texto acadêmico ou documentação derivada.

## Tom e pessoa gramatical (TCC / português acadêmico)

- Na **narração** do trabalho (introdução, metodologia, resultados, conclusão), usar **terceira pessoa** ou construções **impessoais** (`adotou-se`, `executaram-se`, `registra-se`, `convém distinguir`, `torna-se`).
- **Voz do autor:** não usar primeira pessoa (singular nem plural) na prosa do TCC — `eu`, `nós`, `treinei`, `fizemos`, `nosso`, `acreditamos`, `observamos que`, `minha hipótese`, etc., salvo norma explícita da instituição. **Não** tratar isso como “exceção”: na prosa não há lugar para essa pessoa.
- **Trechos do corpus** reproduzidos **entre aspas** como objeto de análise não são voz do autor; são citação do dado — podem conter `eu`, `tu`, coloquialismos e marcas de falante, sem alterar a regra acima (a regra vale para o que o autor escreve fora das aspas).
- Evitar segunda pessoa (`você`) e marcas coloquiais na prosa do autor (`pra`, `tá`, `né`, frases como “só muda o treino” no lugar de formulação impessoal).
- **Revisão obrigatória:** não basta `grep` por `\beu\b` isolado. Verificar também: `treinei`, `treinamos`, `nós `, `nosso`, `nossa`, `fizemos`, `vimos`, `observamos`, `acreditamos`, `penso`, `acho que`, `meu trabalho`, `minha análise`, `você`, e construções informais na **narração** (fora de aspas e fora de títulos normativos da instituição).

## Evitar “texto de IA” ou tom de manual / banca

- Evitar moldes do tipo “como costuma aparecer em estudos”, “marcos para o leitor”, perguntas retóricas endereçadas a um avaliador imaginário, ou justificativas que soem **carta ao professor**.
- Preferir frases diretas, impessoais, com referência a **seção**, **experimento**, **hipótese** ou **literatura**, não a “o leitor entende que…”.
- Termos técnicos em inglês (`trade-off`, `holdout`, `split`) podem permanecer quando já estabelecidos no texto; manter **coerência** com o restante do capítulo.

## Formatação Markdown e normas do curso

- Não abusar de **negrito** no corpo do texto; normas de trabalhos acadêmicos e feedback prévio pedem **redução ou remoção** de negrito para ênfase arbitrária.
- Preferir títulos hierárquicos, dois-pontos ou travessões para estrutura, em vez de destacar parágrafos inteiros em negrito.

## Fonte única e exportação DOCX

- O arquivo-fonte do texto completo do TCC em Markdown é `docs/tcc_final_completo.md`.
- Depois de **edições relevantes** no `.md`, regenerar o Word para não haver divergência entre o que o autor vê no `.md` e no `.docx`:

  ```bash
  scripts/export_tcc_docx.sh
  ```

- Se o usuário relatar trecho errado só no `.docx`, suspeitar de **export desatualizado** antes de reescrever o conteúdo de novo.

## Consistência factual (runs, métricas, apêndices)

- Números de linhas, `run_id`, matrizes de confusão e hashes devem bater com `scripts/classification_runs/*/manifest.json` e `metrics.json`; não inventar datas ou contagens.
- Ao comparar condições “sem pesos” / “com pesos”, manter explícito **mesmo dataset e mesmo split** quando for o caso.

## Escopo das edições

- Alterar só o necessário ao pedido; não fazer “limpeza geral” não solicitada em capítulos que já foram validados pelo orientando, salvo pedido explícito.
