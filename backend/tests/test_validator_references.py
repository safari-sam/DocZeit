from services.validator.references import reference_url


def test_reference_resolver_stays_on_configured_fhir_server():
    base = 'http://fhir:8080/fhir'
    assert reference_url('Patient/123', base) == base + '/Patient/123'
    assert reference_url(base + '/Bundle/123', base) == base + '/Bundle/123'
    for value in ['https://other.example/Patient/123', '//other/Patient/123',
                  'Patient/../123', 'Patient/123?x=1', 'Binary/123',
                  base + '.evil/Patient/123', 'Patient/123/_history/1']:
        assert reference_url(value, base) is None
