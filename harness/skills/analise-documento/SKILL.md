---
name: analise-documento
description: Analisar um processo anexado (ou texto colado) e apontar conformidades e não conformidades documentais, citando as folhas.
---
# Análise de documento

O documento pode estar **anexado à conversa** (use as ferramentas de processo) ou **colado como texto**. A conferência de cálculos, quantitativos, BDI e preços de referência (SINAPI/SICRO) ainda não é feita: diga isso se for pedida.

1. **Comece pelo sumário:** `sumario_do_processo` mostra as peças e as folhas de cada uma. Se não houver sumário, use `buscar_no_processo` com os nomes das peças (edital, contrato, termo aditivo, medição, ART…).
2. **Identifique o que está sendo analisado** (ex.: "1º termo aditivo de prazo do Contrato 12/2025, fls. 230–236").
3. **Levante as exigências normativas** aplicáveis àquela peça no acervo (`buscar_normas`, `ler_dispositivo`): Lei 14.133/2021, INs do TCM-PA (Mural, GEO-Obras), Lei 4.320/1964, Lei 6.496/1977 etc.
4. **Confira cada exigência no processo** (`buscar_no_processo`, `ler_paginas`) e classifique: **Conforme**, **Não conforme** ou **A verificar** — sempre com a base normativa **e a folha** do processo que justifica ("fls. 231").
5. **Só cite folhas que você leu.** Se uma peça esperada não aparece, diga que não foi localizada no processo — não presuma que não existe.
6. Termine com as **providências recomendadas**, em ordem de importância.
