from copy import deepcopy
from uuid import uuid4
from .adapters import ADAPTERS
from .approved import from_case
from .documents import assemble_pdf
from .settings import get_config
from .validation import validate_bundle
from .client import post_transaction, seed_context, read_binary

# Sensitive Binary bytes are cached only until successful transfer; never exposed on GET /cases.
exports = {}
transferred_bundles = {}


def build(case, folder):
    if case.status == 'transferred':
        if case.id not in transferred_bundles: raise ValueError('Transferred export metadata is unavailable')
        bundle = deepcopy(transferred_bundles[case.id])
        binary_id = next(resource['id'] for resource in case.transfer_ack.created if resource['resourceType'] == 'Binary')
        binary = next(entry['resource'] for entry in bundle['entry'] if entry['resource']['resourceType'] == 'Binary')
        binary['data'] = read_binary(binary_id, get_config())
        return bundle
    key = (case.id, case.version)
    if key not in exports:
        config = get_config()
        adapter = ADAPTERS.get(config['adapter'])
        if adapter is None: raise ValueError('Unknown FHIR adapter')
        verifier=case.approved_by or case.reviewed_by or case.created_by
        if case.patient is None or verifier is None or verifier.role!='physician':
            raise ValueError('A selected patient and approving physician are required for FHIR export')
        patient={**case.patient.model_dump(),'id':case.patient.patient_number}
        practitioner={'id':verifier.practitioner_id,'name':verifier.display_name}
        approved = from_case(case, patient, practitioner, assemble_pdf(case.pages, folder))
        exports[key] = adapter(approved, config)
    return deepcopy(exports[key])


def validate(bundle):
    return validate_bundle(bundle, get_config())


def send(bundle):
    config = get_config()
    return post_transaction(bundle, config)


def forget_source(case_id):
    for key in [key for key in exports if key[0] == case_id]:
        del exports[key]


def retain_export_metadata(case_id, bundle):
    copy = deepcopy(bundle)
    for entry in copy['entry']:
        if entry['resource']['resourceType'] == 'Binary': entry['resource'].pop('data', None)
    transferred_bundles[case_id] = copy
