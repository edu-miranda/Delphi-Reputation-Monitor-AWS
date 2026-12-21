#!/usr/bin/env python3
"""Valida os templates do Delphi na regiao do projeto, mostrando so o que importa."""
import sys, glob
from cfnlint import api

REGIAO = ['us-east-1']
IGNORAR = {'I4010',   # sugestao de bloco Context, que o projeto nao usa
           'W3002'}  # avisa que Code local exige 'aws cloudformation package' - e o esperado

ruim = 0
for arq in sorted(sys.argv[1:] or glob.glob('*.yaml')):
    achados = [m for m in api.lint_all(open(arq).read())
               if m.rule.id not in IGNORAR]
    # lint_all varre todas as regioes; refaz so na do projeto para os erros reais
    achados = [m for m in api.lint(open(arq).read(), regions=REGIAO)
               if m.rule.id not in IGNORAR]
    graves = [m for m in achados if m.rule.id.startswith(('E', 'W'))]
    print(f"{arq}: {len(graves)} grave(s), {len(achados) - len(graves)} aviso(s)")
    for m in achados:
        marca = '  ERRO ' if m.rule.id.startswith('E') else '  avis '
        print(f"{marca}{m.rule.id} L{m.linenumber} {m.message}")
    ruim += len(graves)

print('\nOK' if not ruim else f'\n{ruim} problema(s) grave(s)')
sys.exit(1 if ruim else 0)
