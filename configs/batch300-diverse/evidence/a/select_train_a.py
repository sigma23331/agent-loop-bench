"""Select source-locked task-only additions independent of the frozen evaluation pools."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys

from taxonomy_attach import attach

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PROJECTS = Path('/Users/sigma2331/Desktop/\u4ee3\u7801')
BENCH = PROJECTS / 'agent-loop-bench'
NL2 = PROJECTS / 'reference_bench/NL2RepoBench'
PRODUCTION = Path('/private/tmp/diverse-cloud-1000/production')
NL2_REV = '781a1da1ee41fb8edb0bed22f586d69111610edf'
SCI_CODE_REV = 'e3158ea011d4235245a547460d3688d7ccbf9900'
SCI_DATA_REV = '4510f6a6aa27c43fad7b43da2c59602a86e88480'
SCI_DATA = 'https://huggingface.co/datasets/SciCode1/SciCode'
SCI_CODE = 'https://github.com/scicode-bench/SciCode'
SCI_NUMERIC = 'https://drive.google.com/file/d/17G_k65N_6yFFZ2O-jQH00Lh6iaw3z-AW/view'
NL2_SOURCE = 'https://github.com/multimodal-art-projection/NL2RepoBench'
TRAIN_CLOUD_REV = 'e75473a9f458488772a4c9342e290f38c2456948'
NO_TRAIN = re.compile(r'\b(?:canary|do not use (?:this|these|the dataset) for training|must not be used for train(?:ing)?|training use is prohibited)\b', re.I)
SCI_TASK_FAMILY = {'4':'incomplete_cholesky', '10':'periodic_electrostatics', '47':'canonical_internal_energy',
                   '49':'nbody_gravitational_trajectories', '70':'neutrino_flavor_oscillation', '78':'driven_damped_pendulum',
                   '53':'stochastic_predator_prey_dynamics', '59':'variational_quantum_eigensolver',
                   '66':'layered_material_interaction', '72':'lattice_spin_phase_transition'}
NL2_ALIASES = {'flasky': {'flasky','miguelgrinberg/flasky'}, 'synthetic': {'synthetic','synthetic-data-kit'},
               'more-Itertools': {'more-itertools','more_itertools'}, 'verifiers': {'verifiers','willccbb/verifiers'},
               'arxiv-mcp-server': {'arxiv-mcp-server'}, 'mootdx': {'mootdx'},
               'autojump': {'autojump'}, 'gitingest': {'gitingest'}}


def read(path):
    return json.loads(path.read_text())


def fingerprint(blob):
    return sha256(blob).hexdigest()


def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')


def normalize(label):
    return re.sub(r'[^a-z0-9]', '', label.rstrip('/').split('/')[-1].casefold())


def published_blob(path):
    rel = path.relative_to(NL2).as_posix()
    frozen = subprocess.check_output(['git', '-C', str(NL2), 'show', f'{NL2_REV}:{rel}'])
    assert frozen == path.read_bytes(), path
    return frozen


def audited_selection():
    old = read(BENCH / 'configs/batch100/combined-index.json')['tasks']
    prior = read(BENCH / 'configs/batch300/combined-index.json')['tasks'][100:]
    proposed = [row for side in 'abc' for row in read(ROOT / side / 'index.json')]
    official = ROOT / 'release/configs/batch300-diverse/combined-index.json'
    if official.exists():
        proposed.extend(read(official)['tasks'])
    protected = old + prior + proposed
    cloud = [json.loads(line) for path in sorted(PRODUCTION.glob('batch-??.jsonl'))
             for line in path.read_text().splitlines()]
    assert len(old) == 100 and len(cloud) == 1000
    aliases = {normalize(r['repo']) for r in cloud}
    aliases.update(normalize(row[key]) for row in protected
                   for key in ('repository','repository_family','repository_group') if row.get(key))
    old_ids = {(row['benchmark'], normalize(row['instance_id'])) for row in protected}
    prompt_hashes = {row['instruction_sha256'] for row in protected if row.get('instruction_sha256')}
    for row in old:
        prompt = BENCH / row['task_path'] / 'instruction.md'
        if prompt.is_file():
            prompt_hashes.add(fingerprint(prompt.read_bytes()))
    return aliases, old_ids, prompt_hashes


def row_fields(benchmark, instance, goal, difficulty, basis, distinct):
    return dict(benchmark=benchmark, instance_id=instance, source=benchmark, original_instance_id=instance,
                goal=goal, difficulty=difficulty, difficulty_confidence='medium', difficulty_basis=basis,
                task_form='from_scratch', task_type='scientific_implementation' if benchmark=='SciCode' else 'repo_from_spec',
                independence_basis=distinct, split='local_train_only', selection_status='selected_task_only',
                evidence_level='static_source_locked', score=None, execution='not_run',
                trajectory=None, trajectory_available=False, model_calls=0)


def nl2_record(row, heads, aliases, used):
    instance = row['instance_id']
    source = NL2 / 'test_files' / instance
    names = {normalize(alias) for alias in NL2_ALIASES[instance]}
    if (row['benchmark'], normalize(instance)) in used or names & aliases:
        return 'repository_alias_overlap'
    digest = heads.get(instance, {}).get('pinned')
    if not digest or not re.search(r'@sha256:[a-f0-9]{64}$', digest):
        return 'official_image_head_unverified'
    docs = {name: published_blob(source / name) for name in ('start.md', 'test_commands.json',
                                                              'test_files.json','test_case_count.txt')}
    instruction = docs['start.md'].decode()
    if NO_TRAIN.search(instruction):
        return 'explicit_training_restriction_or_canary'
    commands = json.loads(docs['test_commands.json'])
    testcase_count = int(docs['test_case_count.txt'])
    paths = json.loads(docs['test_files.json'])
    assert testcase_count > 0 and paths and any('pytest' in cmd for cmd in commands)
    locus = f'{NL2_SOURCE}/tree/{NL2_REV}/test_files/{instance}'
    row.update(task_id='nl2-'+instance.lower(), repository=instance.lower(), repo=instance.lower(),
               repository_family=normalize(instance), source_revision=NL2_REV, source_locator=locus,
               local_instruction_path=str(source/'start.md'), instruction=instruction,
               instruction_sha256=fingerprint(docs['start.md']), original_instruction_sha256=fingerprint(docs['start.md']),
               material_sha256={name: fingerprint(blob) for name, blob in docs.items()},
               training_policy={'status':'no_explicit_training_restriction_found_in_reviewed_sources',
                                'visibility':'user_authorized_internal_split',
                                'repository_license_issue':f'{NL2_SOURCE}/issues/18',
                                'publisher_restriction_evidence':f'{NL2_SOURCE}/blob/{NL2_REV}/readme.md'},
               start={'form':'source_free_workspace', 'path':'/workspace', 'dependency_image':digest,
                      'reconstruction':'Start from an empty implementation; dependencies preinstalled in the publisher image. Clean publisher source and target distribution before solving.'},
               scoring={'entrypoint':'publisher test commands in pinned image', 'environment_image':digest,
                        'official_test_commands':commands, 'official_test_paths':paths, 'declared_test_count':testcase_count,
                        'normalized_score':'min(official passed tests / official declared case count, 1)',
                        'evidence_status':'publisher manifest digest and fixed commands/paths verified; image contents and runtime not checked'},
               source_links={'dataset':locus, 'runner':f'{NL2_SOURCE}/blob/{NL2_REV}/openhands/post_processor.py'})
    return None


def sci_records(scratch):
    records = {}
    for split in ('dev','test'):
        offset = 0
        for line, raw in enumerate((scratch/f'scicode-{split}.jsonl').read_bytes().splitlines(keepends=True),1):
            content = json.loads(raw)
            key = str(content['problem_id'])
            assert key not in records
            records[key]=(split,line,offset,raw,content)
            offset+=len(raw)
    return records


def sci_record(row, input_rows, evidence, used):
    instance=row['instance_id']
    if ('SciCode',normalize(instance)) in used:
        return 'frozen_or_new_evaluation_identity_overlap'
    split,line,offset,raw,source=input_rows[instance]
    verify=evidence.get(instance)
    if not verify or not verify['matched'] or verify['original_row_sha256'] != fingerprint(raw):
        return 'upstream_hdf5_groups_unverified'
    fields=[f'# {source["problem_name"]}', source['problem_description_main'], source['problem_io'],
            source['problem_background_main'], '## Required imports', '```python\n'+source['required_dependencies']+'\n```']
    scaffold = [source['required_dependencies']]
    for step in source['sub_steps']:
        number = step['step_number']
        header = step['function_header']
        end = step.get('return_line','')
        fields.extend([f'## {number}',step['step_description_prompt'],step['step_background'],
                       '```python\n'+header+'\n'+end+'\n```'])
        scaffold.append(header)
    instruction='\n\n'.join(field for field in fields if field.strip())+'\n'
    if NO_TRAIN.search(instruction):
        return 'explicit_training_restriction_or_canary'
    path=f'problems_{split}.jsonl'
    locus=f'{SCI_DATA}/blob/{SCI_DATA_REV}/{path}'
    row.update(task_id='scicode-'+instance, repository='scicode-bench/SciCode', repo='scicode-bench/SciCode',
               repository_family='scicode:'+SCI_TASK_FAMILY[instance], scientific_family=SCI_TASK_FAMILY[instance],
               source_locator=locus, source_revision=SCI_DATA_REV, source_filename=path,
               source_split=split, source_line=line, source_byte_offset=offset, source_byte_length=len(raw),
               split_adaptation='official_dev_to_user_train' if split=='dev' else 'independent_official_problem_to_user_train',
               source_row_sha256=fingerprint(raw), instruction=instruction, instruction_sha256=fingerprint(instruction.encode()),
               instruction_representation='original ordered text, headers and dependencies; no solution or numeric answer',
               training_policy={'status':'apache-2.0_dataset_card_no_explicit_training_restriction_found',
                                'visibility':'user_authorized_internal_split', 'dataset_card':SCI_DATA,
                                'publisher_faq':'https://scicode-bench.github.io/faq/'},
               start={'form':'empty_implementation_with_original_headers', 'output':'solution.py',
                      'official_function_headers':[step['function_header'] for step in source['sub_steps']],
                      'dependencies':source['required_dependencies'], 'start_scaffold_sha256':fingerprint('\n\n'.join(scaffold).encode())},
               scoring={'entrypoint':'official SciCode staged evaluator', 'code_commit':SCI_CODE_REV,
                        'official_numeric_fixture_url':SCI_NUMERIC, 'fixture_group_paths':verify['groups'],
                        'official_total_expected_cases':sum(x['declared_cases'] for x in verify['groups'].values()),
                        'rule':'all original per-step cases must pass',
                        'evidence_status':'HDF5 source group membership and expected case count checked by HTTP byte ranges; no tests executed'},
               source_links={'dataset':locus,'runner':f'{SCI_CODE}/tree/{SCI_CODE_REV}','numeric_fixture':SCI_NUMERIC})
    return None


def main():
    scratch=Path(sys.argv[1])
    aliases, used, frozen_prompts = audited_selection()
    heads=dict(read(HERE/'nl2-image-heads.json'))
    heads.update(read(scratch/'nl2-extra-heads.json'))
    dump(HERE/'train-nl2-image-heads.json',{k:heads[k] for k in NL2_ALIASES if k in heads})
    sci=sci_records(scratch)
    fixtures=read(HERE/'train-scicode-groups.json')['exact_group_matches']
    selected=[]
    excluded=[]
    seen_families=set()
    for line in (HERE/'train-a-reviews.tsv').read_text().splitlines():
        benchmark, instance, category, level, goal, basis, distinct=line.split('\t')
        row=row_fields(benchmark,instance,goal,level,basis,distinct)
        reason=(nl2_record(row,heads,aliases,used) if benchmark=='NL2RepoBench' else
                sci_record(row,sci,fixtures,used))
        if reason is None and row['instruction_sha256'] in frozen_prompts:
            reason='exact_frozen_or_selected_prompt_overlap'
        if reason:
            excluded.append({'benchmark':benchmark,'instance_id':instance,'reason':reason})
            continue
        attach(row,category)
        assert (benchmark,row['repository_family']) not in seen_families
        seen_families.add((benchmark,row['repository_family']))
        frozen_prompts.add(row['instruction_sha256'])
        selected.append(row)
    dump(HERE/'train-selected.json',selected)
    dump(HERE/'train-selected-audit.json',dict(training_base_version=TRAIN_CLOUD_REV,
         counts=dict(Counter(row['benchmark'] for row in selected)), difficulties=dict(Counter(row['difficulty'] for row in selected)),
         protected_evaluation_pools=['frozen_batch100','previous_batch300_additions','all current a/b/c evaluation pools'],
         selection_exclusions=excluded, runtime_controls_started=0, trajectories_generated=0, tasks_executed=0,
         image_layers_downloaded=0, models_trained=0))
    print('selected',len(selected),dict(Counter(row['benchmark'] for row in selected)),'exclusions',excluded)


if __name__=='__main__':
    main()
