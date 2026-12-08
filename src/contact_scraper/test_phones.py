# Standalone test script: python3 -m src.contact_scraper.test_phones
# Zero network; fixture HTML only.

from pathlib import Path

from .extract_phones import extract_phones, region_from_domain
from .html_text import build_page

FIXTURES = Path(__file__).parent / 'fixtures'


def load_fixture_page():
    html = (FIXTURES / 'phones_intl.html').read_text(encoding='utf-8')
    return build_page('https://acme.de/contact', html)


def hits_by_key(hits):
    return {h['key']: h for h in hits}


def test_region_from_domain():
    assert region_from_domain('sub.example.co.uk') == 'GB'
    assert region_from_domain('example.com') is None
    assert region_from_domain('example.de') == 'DE'
    assert region_from_domain('shop.example.com.au') == 'AU'
    assert region_from_domain('example.us') == 'US'
    assert region_from_domain('example.fr') == 'FR'
    assert region_from_domain('example.io') is None
    assert region_from_domain('example.co') is None  # generic use of .co
    assert region_from_domain('https://www.example.co.uk/contact') == 'GB'
    assert region_from_domain('') is None


def test_tel_href_in_footer(result):
    phones = hits_by_key(result)
    hit = phones.get('+14155552671')
    assert hit is not None, phones
    assert hit['value'] == '+14155552671'
    assert hit['from_href'] is True
    assert hit['in_footer'] is True


def test_german_number_region(result):
    phones = hits_by_key(result)
    hit = phones.get('+49301234567')
    assert hit is not None, phones
    assert hit['value'] == '+49301234567'
    assert hit['region_match'] is True
    assert hit['from_href'] is False


def test_date_and_year_absent(result):
    all_hits = result
    for hit in all_hits:
        assert '20181110' not in hit['key'], hit          # date 2018-11-10
        assert '2018-11-10' not in hit['value'], hit
        assert hit['key'] != '2020' and hit['value'] != '2020', hit


def test_order_number_not_a_phone(result):
    # An 8-digit order number parses as a "valid" DE number under the region
    # fallback; it must never be promoted to phones (uncertain bucket is gone,
    # so it simply disappears).
    for hit in result:
        assert '84591203' not in hit['key'], hit


def test_tel_and_text_merge_one_key(result):
    # tel:+14155552671 and the "(415) 555-2671" / "+1 (415) 555-2671" text
    # forms must collapse into exactly one phones entry.
    matching = [h for h in result if '4155552671' in h['key']]
    assert len(matching) == 1, result
    assert matching[0]['key'] == '+14155552671'


def test_extra_candidates():
    page = load_fixture_page()
    result = extract_phones(page, region='DE',
                            extra_candidates=('+14155550132',))
    phones = hits_by_key(result)
    hit = phones.get('+14155550132')
    assert hit is not None, phones
    assert hit['from_href'] is True
    assert hit['in_footer'] is False


def test_tel_href_union_when_phonenumbers_rejects():
    # tel: OR validated is a union: an href number phonenumbers rejects but
    # the phone-shape regex accepts still lands in phones, digits-only key.
    html = '<p><a href="tel:12-345-678-901234">call</a></p>'
    page = build_page('https://acme.com/', html)
    result = extract_phones(page, region=None)
    phones = hits_by_key(result)
    hit = phones.get('12345678901234')
    assert hit is not None, result
    assert hit['value'] == '12345678901234'
    assert hit['from_href'] is True
    assert hit['in_footer'] is False


def test_audit_precision_canary():
    # One page holding every audited junk class + one real number: the output
    # must be exactly that number (dates, registry ids and truncated
    # fragments of the number itself all filtered/merged away).
    from .aggregate import build_output
    from .html_text import build_page
    page_obj = build_page('https://a.dk/contact',
                          '<p>Stand: 31.07.2026. CVR no. 40596860. '
                          'Call +45 41 11 10 75.</p>')
    record = {'url': page_obj.url, 'is_homepage': False,
              'weight_class': 'contact', 'emails': [], 'socials': [],
              'phones': extract_phones(page_obj, 'DK')}
    out = build_output('a.dk', [record])
    assert [p['value'] for p in out['phones']] == ['+4541111075'], out['phones']
    assert 'phones_uncertain' not in out   # removed from the product


def test_text_noise_never_valid():
    # Junk digit shapes must never land in phones (with the uncertain bucket
    # gone they are simply dropped at extraction time).
    from .html_text import build_page
    html = ('<p>Ducati 1200 2015, 950 2017. Ref 000123456, id 336359125457, '
            'server 49.36.137.230. Mobile 07911 123456.</p>')
    result = extract_phones(build_page('https://a.com/', html), None)
    values = [p['value'] for p in result]
    for junk in ('1200 2015', '950 2017', '000123456', '336359125457',
                 '49.36.137.230', '07911 123456'):
        assert junk not in values, (junk, values)


def test_json_ld_telephone():
    # schema.org "telephone" is the business's number stated outright; it was
    # never read. National format is read with the site's country.
    import json

    def phones(data, url, region):
        html = (f'<html><head><script type="application/ld+json">{json.dumps(data)}</script>'
                '</head><body><p>Book a visit</p></body></html>')
        return extract_phones(build_page(url, html), region)

    hits = phones({'@type': 'Dentist', 'name': 'Acme', 'telephone': '+30 210 1234567'},
                  'https://acme.gr/', None)
    assert [h['value'] for h in hits] == ['+302101234567'], hits
    assert hits[0]['from_href'] is True
    hits = phones({'@type': 'LocalBusiness', 'telephone': ['tel:030 901820', 'n/a'],
                   'contactPoint': [{'@type': 'ContactPoint', 'telephone': '+49 30 901821'}]},
                  'https://acme.de/', 'DE')
    assert sorted(h['value'] for h in hits) == ['+4930901820', '+4930901821'], hits
    assert all(h['region_match'] for h in hits)
    # in the order the page writes them (the first seen wins a tie in ranking)
    hits = phones([{'@type': 'LocalBusiness', 'telephone': '+49 30 901820',
                    'contactPoint': [{'@type': 'ContactPoint', 'telephone': '+49 30 901821'},
                                     {'@type': 'ContactPoint', 'telephone': '+49 30 901822'}]},
                   {'@type': 'Person', 'telephone': '+49 30 901823'}],
                  'https://acme.de/', 'DE')
    assert [h['value'] for h in hits] == ['+4930901820', '+4930901821', '+4930901822',
                                          '+4930901823'], hits
    # the same number in the page text and in the data: one entry
    html = ('<html><head><script type="application/ld+json">{"@type": "Store", '
            '"telephone": "+49 30 901820"}</script></head><body><p>Tel. 030 901820</p></body></html>')
    hits = extract_phones(build_page('https://acme.de/', html), 'DE')
    assert [h['value'] for h in hits] == ['+4930901820'], hits


def main():
    test_region_from_domain()
    result = extract_phones(load_fixture_page(), region='DE')
    test_tel_href_in_footer(result)
    test_german_number_region(result)
    test_date_and_year_absent(result)
    test_order_number_not_a_phone(result)
    test_tel_and_text_merge_one_key(result)
    test_extra_candidates()
    test_text_noise_never_valid()
    test_audit_precision_canary()
    test_tel_href_union_when_phonenumbers_rejects()
    test_json_ld_telephone()


if __name__ == '__main__':
    main()
    print('contact_scraper.test_phones tests OK')
