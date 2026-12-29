from django.test import TestCase

from catalog.models import Category, Era, Item, MusicLabel, Report


class CatalogViewsTestCase(TestCase):
    fixtures = ['catalog_test_data.yaml']

    def test_index_view(self):
        resp = self.client.get('/')
        self.assertEqual(resp.status_code, 200)

    def test_category_view_invalid_category(self):
        resp = self.client.get('/strobe-light/')
        self.assertEqual(resp.status_code, 404)

    def test_category_view_valid_category(self):
        resp = self.client.get('/the-fragile/')
        self.assertEqual(resp.status_code, 200)
        self.assertTrue('listing' in resp.context)

        listing = resp.context['listing']
        self.assertEqual(len(listing['categories']), 1)

        category = listing['categories'][0]
        self.assertEqual(category['name'], 'The Fragile')

    def test_category_view_item_list(self):
        resp = self.client.get('/the-fragile/')
        listing = resp.context['listing']
        category = listing['categories'][0]
        self.assertEqual(category['items'].count(), 1)

        item = category['items'].first()
        self.assertEqual(item.pk, 1)
        self.assertEqual(item.name, "The Fragile")

    def test_item_view_invalid_category_invalid_item(self):
        resp = self.client.get('/strobe-light/2/')
        self.assertEqual(resp.status_code, 404)

    def test_item_view_valid_category_invalid_item(self):
        resp = self.client.get('/the-fragile/2/')
        self.assertEqual(resp.status_code, 404)

    def test_item_view_invalid_category_valid_item(self):
        resp = self.client.get('/strobe-light/1/')
        self.assertEqual(resp.status_code, 404)

    def test_item_view_valid_category_valid_item(self):
        resp = self.client.get('/the-fragile/1/')
        self.assertTrue(resp.status_code, 200)
        self.assertTrue('item' in resp.context)

        item = resp.context['item']
        self.assertEqual(item.pk, 1)
        self.assertEqual(item.name, "The Fragile")

class ItemTagTestCase(TestCase):
    """Issue #96: an underscore in an item's name broke its links."""

    fixtures = ['catalog_test_data.yaml']

    def setUp(self):
        self.item = Item.objects.get(pk=1)
        self.item.name = 'tourbook: with_teeth 2006'
        self.item.old_key = '01-90026'
        self.item.save()

    def test_tag_has_no_underscores(self):
        self.assertNotIn('_', self.item.tag())

    def test_listing_links_to_item(self):
        resp = self.client.get('/the-fragile/')
        self.assertContains(resp, f'href="/the-fragile/{self.item.tag()}/"')
        self.assertNotContains(resp, 'href=""')

    def test_item_page_loads_from_tag(self):
        resp = self.client.get(f'/the-fragile/{self.item.tag()}/')
        self.assertEqual(resp.status_code, 200)

    def test_legacy_url_redirects_to_item(self):
        resp = self.client.get('/item.asp', {'key': '01-90026'})
        self.assertRedirects(
            resp, f'/the-fragile/{self.item.tag()}/',
            status_code=301, fetch_redirect_response=False,
        )


class ReportSortingTestCase(TestCase):
    """Issue #87: report pages sort alphabetically by default, with headers."""

    fixtures = ['catalog_test_data.yaml']

    def setUp(self):
        Report.objects.create(
            name='Items By Music Label', tag='label', model='MusicLabel',
            field='music_labels', n_columns=1, icon='reports/label.jpg',
        )
        Report.objects.create(
            name='Items By Era', tag='era', model='Era', field='era', n_columns=1,
            icon='reports/era.jpg',
        )
        # Created out of alphabetical order. Item counts: Interscope 3,
        # Zoo Entertainment 2, A&M 1, nothing 1 (the fixture's label).
        for name, count in [('Zoo Entertainment', 2), ('Interscope', 3), ('A&M', 1)]:
            label = MusicLabel.objects.create(name=name, url='https://example.com')
            for _ in range(count):
                self.copy_item().music_labels.set([label])
        # Created after the fixture's "the fragile era"; chronology is by id.
        era = Era.objects.create(name='pretty hate machine era', description='')
        self.copy_item(era=era)

    def copy_item(self, **changes):
        item = Item.objects.get(pk=1)
        item.pk = None
        for field, value in changes.items():
            setattr(item, field, value)
        item.save()
        return item

    def names(self, path):
        resp = self.client.get(path)
        self.assertEqual(resp.status_code, 200)
        return [entry.name for row in resp.context['entries'] for entry in row]

    def test_default_is_alphabetical_ignoring_case(self):
        self.assertEqual(
            self.names('/by-label/'),
            ['A&M', 'Interscope', 'nothing', 'Zoo Entertainment'],
        )

    def test_sort_by_name(self):
        self.assertEqual(
            self.names('/by-label/?sort=name'),
            ['A&M', 'Interscope', 'nothing', 'Zoo Entertainment'],
        )

    def test_sort_by_count_most_first_ties_alphabetical(self):
        self.assertEqual(
            self.names('/by-label/?sort=count'),
            ['Interscope', 'Zoo Entertainment', 'A&M', 'nothing'],
        )

    def test_unknown_sort_falls_back_to_default(self):
        self.assertEqual(self.names('/by-label/?sort=bogus')[0], 'A&M')

    def test_column_headers_link_to_sorts(self):
        resp = self.client.get('/by-label/')
        self.assertContains(resp, '<th')
        self.assertContains(resp, 'href="?sort=name"')
        self.assertContains(resp, 'href="?sort=count"')
        self.assertContains(resp, 'music label')

    def test_era_default_keeps_chronological_order(self):
        self.assertEqual(
            self.names('/by-era/'), ['the fragile era', 'pretty hate machine era']
        )


class LinkPreviewTestCase(TestCase):
    """Issue #57: pages carry Open Graph tags so shared links unfurl well."""

    fixtures = ['catalog_test_data.yaml']

    def meta(self, resp, prop):
        import re

        html = resp.content.decode()
        match = re.search(
            rf'<meta (?:property|name)="{re.escape(prop)}" content="([^"]*)"', html
        )
        return match and match.group(1)

    def test_item_page_previews_first_image(self):
        from catalog.models import ItemImage, ItemImageType

        kind = ItemImageType.objects.create(name='front')
        item = Item.objects.get(pk=1)
        ItemImage.objects.create(item=item, type=kind, image='item_images/back.jpg', order=2)
        ItemImage.objects.create(item=item, type=kind, image='item_images/front.jpg', order=1)

        resp = self.client.get(f'/the-fragile/{item.tag()}/')
        self.assertEqual(
            self.meta(resp, 'og:image'), 'http://testserver/media/item_images/front.jpg'
        )
        self.assertEqual(self.meta(resp, 'twitter:card'), 'summary_large_image')
        self.assertEqual(self.meta(resp, 'og:title'), item.name)
        description = self.meta(resp, 'og:description')
        self.assertIn(item.description, description)
        self.assertIn(str(item.year), description)
        self.assertEqual(
            self.meta(resp, 'og:url'), f'http://testserver/the-fragile/{item.tag()}/'
        )

    def test_item_without_images_has_no_preview_image(self):
        item = Item.objects.get(pk=1)
        resp = self.client.get(f'/the-fragile/{item.tag()}/')
        self.assertIsNone(self.meta(resp, 'og:image'))
        self.assertEqual(self.meta(resp, 'twitter:card'), 'summary')
        self.assertEqual(self.meta(resp, 'og:title'), item.name)

    def test_site_pages_describe_the_site(self):
        resp = self.client.get('/')
        self.assertEqual(self.meta(resp, 'og:site_name'), 'nincatalog.com')
        self.assertIn('Nine Inch Nails', self.meta(resp, 'og:description'))
        self.assertIn('Nine Inch Nails', self.meta(resp, 'description'))

    def test_category_page_titles_preview_with_category(self):
        resp = self.client.get('/the-fragile/')
        self.assertEqual(self.meta(resp, 'og:title'), 'The Fragile')

    def test_category_page_previews_category_icon(self):
        Category.objects.filter(tag='the-fragile').update(icon='categories/fragile.jpg')
        resp = self.client.get('/the-fragile/')
        self.assertEqual(
            self.meta(resp, 'og:image'),
            'http://testserver/media/categories/fragile.jpg',
        )
        self.assertEqual(self.meta(resp, 'twitter:card'), 'summary')

    def test_report_pages_preview_report_icon(self):
        Report.objects.create(
            name='Items By Era', tag='era', model='Era', field='era', n_columns=1,
            icon='reports/era.jpg',
        )
        era = Item.objects.get(pk=1).era
        for path in ('/by-era/', f'/by-era/{era.pk}/'):
            with self.subTest(path=path):
                resp = self.client.get(path)
                self.assertEqual(
                    self.meta(resp, 'og:image'),
                    'http://testserver/media/reports/era.jpg',
                )
                self.assertEqual(self.meta(resp, 'twitter:card'), 'summary')


class ItemAdminTestCase(TestCase):
    fixtures = ['catalog_test_data.yaml']

    def setUp(self):
        from django.contrib.auth import get_user_model

        user = get_user_model().objects.create_superuser('admin', password='pw')
        self.client.force_login(user)
        self.item = Item.objects.get(pk=1)
        self.item.old_key = 'LEGACY01'
        self.item.save()
        extra_label = MusicLabel.objects.create(name='Interscope')
        self.item.music_labels.set([MusicLabel.objects.first(), extra_label])

    def get(self, path):
        return self.client.get(path, HTTP_HOST='admin.localhost')

    def post(self, path, data):
        return self.client.post(path, data, HTTP_HOST='admin.localhost')

    def assertIsCopyOfItem(self, copy):
        self.assertNotEqual(copy.pk, self.item.pk)
        self.assertEqual(copy.name, self.item.name)
        self.assertEqual(copy.category, self.item.category)
        self.assertIsNone(copy.old_key)
        self.assertQuerySetEqual(
            copy.music_labels.order_by('pk'),
            self.item.music_labels.order_by('pk'),
        )

    def test_changelist_distinguishes_items_with_same_display_name(self):
        self.item.description = 'First <variant>'
        self.item.catalog_number = 'TEST-001'
        self.item.save()
        other = self.item.duplicate()
        other.description = 'Second variant'
        other.catalog_number = 'TEST-002'
        other.save()

        self.assertEqual(str(self.item), str(other))
        resp = self.get('/catalog/item/')
        self.assertEqual(resp.status_code, 200)
        self.assertIn('description', resp.context['cl'].list_display)
        self.assertIn('catalog_number', resp.context['cl'].list_display)
        self.assertIn('id', resp.context['cl'].list_display)
        self.assertContains(resp, 'First &lt;variant&gt;')
        self.assertContains(resp, 'Second variant')
        self.assertContains(resp, 'TEST-001')
        self.assertContains(resp, 'TEST-002')
        for item in (self.item, other):
            self.assertContains(resp, f'href="/catalog/item/{item.pk}/change/"')
            self.assertContains(resp, f'<td class="field-id">{item.pk}</td>', html=True)

    def test_changelist_offers_duplicate_action(self):
        resp = self.get('/catalog/item/')
        self.assertEqual(resp.status_code, 200)
        actions = [name for name, _ in resp.context['action_form'].fields['action'].choices]
        self.assertIn('duplicate', actions)
        self.assertIn('delete_selected', actions)

    def test_add_form_renders(self):
        self.assertEqual(self.get('/catalog/item/add/').status_code, 200)

    def test_change_form_offers_duplicate_action(self):
        resp = self.get('/catalog/item/1/change/')
        self.assertEqual(resp.status_code, 200)
        actions = [name for name, _ in resp.context['action_form'].fields['action'].choices]
        self.assertEqual(actions[1:], ['duplicate'])

    def test_duplicate_from_change_form_opens_copy(self):
        resp = self.post(
            '/catalog/item/1/change/',
            {'CHANGE_FORM-action': 'duplicate', '_selected_action': ['1']},
        )
        copy = Item.objects.latest('pk')
        self.assertIsCopyOfItem(copy)
        self.assertRedirects(
            resp, f'/catalog/item/{copy.pk}/change/', fetch_redirect_response=False
        )

    def test_duplicate_from_changelist_copies_each_selected(self):
        other = Item.objects.get(pk=1)
        other.pk = None
        other.name = 'Other Item'
        other.save()
        before = Item.objects.count()
        resp = self.post(
            '/catalog/item/',
            {'action': 'duplicate', '_selected_action': ['1', str(other.pk)]},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Item.objects.count(), before + 2)
        self.assertIsCopyOfItem(Item.objects.filter(name=self.item.name).latest('pk'))
