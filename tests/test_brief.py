from tests.support import WorkbenchTest


class BriefTests(WorkbenchTest):
    def test_v1_issue_middle_sentences(self):
        revision, fixed = self.prepare()
        brief = self.issue(fixed, 'C1', 1, 3)
        selection = brief['selection']
        self.assertEqual(brief['frozen_id'], fixed['frozen_id'])
        self.assertEqual((selection['chapter_id'], selection['start'], selection['end']), ('C1', 1, 3))
        self.assertEqual([sentence['text'] for sentence in selection['sentences']], ['石碑', '渡口'])
        self.assertEqual(selection['sentences'], fixed['structure']['chapters'][0]['sentences'][1:3])
        self.assertEqual(fixed['revision_id'], revision['revision_id'])

    def test_v1_brief_snapshot(self):
        revision, fixed = self.prepare()
        brief = self.issue(fixed, 'C1', 1, 3)
        updated = self.edit(revision, {'op': 'replace', 'chapter': 'C1', 'at': 1, 'text': '新碑'})
        replacement = self.freeze(updated)
        self.assertNotEqual(replacement['frozen_id'], fixed['frozen_id'])
        self.assertEqual(self.client.get(f"/fixed/{fixed['frozen_id']}"), fixed)
        self.assertEqual(self.client.get(f"/briefs/{brief['brief_id']}"), brief)
        new_brief = self.issue(replacement, 'C1', 1, 3)
        self.assertEqual([item['text'] for item in new_brief['selection']['sentences']], ['新碑', '渡口'])

    def test_v1_stale_parent(self):
        revision, _ = self.prepare()
        accepted = self.edit(revision, {'op': 'replace', 'chapter': 'C1', 'at': 0, 'text': '新门厅'})
        self.error(409, 'stale_parent', 'POST', '/drafts/walk/revisions', {
            'parent_revision': revision['revision_id'],
            'edits': [{'op': 'replace', 'chapter': 'C2', 'at': 0, 'text': '新归途'}],
        })
        self.assertEqual(self.count('revisions'), 2)
        self.assertEqual(self.client.get('/drafts/walk')['revision_id'], accepted['revision_id'])
        fixed = self.freeze(accepted)
        self.assertEqual(self.issue(fixed, 'C1', 0, 1)['selection']['sentences'][0]['text'], '新门厅')
        self.assertEqual(self.issue(fixed, 'C2', 0, 1)['selection']['sentences'][0]['text'], '归途')

    def test_v1_invalid_edit(self):
        self.error(422, 'invalid_edit', 'POST', '/drafts', {
            'draft_id': 'bad', 'edits': [{'op': 'add_chapter', 'chapter': 'C1', 'title': '坏章位', 'at': 2}],
        })
        self.assertEqual(self.count('drafts'), 0)
        self.assertEqual(self.count('revisions'), 0)
        revision, _ = self.prepare()
        first_change = {'op': 'replace', 'chapter': 'C1', 'at': 0, 'text': '临时改稿'}
        bad_operations = [
            {'op': 'move_chapter', 'chapter': 'C2', 'at': 8},
            {'op': 'resegment', 'chapter': 'C1', 'segments': [2, 1]},
        ]
        for invalid in bad_operations:
            with self.subTest(operation=invalid['op']):
                self.error(422, 'invalid_edit', 'POST', '/drafts/walk/revisions', {
                    'parent_revision': revision['revision_id'], 'edits': [first_change, invalid],
                })
                self.assertEqual(self.count('revisions'), 1)
                self.assertEqual(self.client.get('/drafts/walk')['revision_id'], revision['revision_id'])
                self.assertEqual(self.client.get(f"/revisions/{revision['revision_id']}"), revision)
        good = self.edit(revision, {'op': 'resegment', 'chapter': 'C1', 'segments': [1, 3]})
        chapter = good['structure']['chapters'][0]
        self.assertEqual(chapter['segments'], [1, 3])
        self.assertEqual(chapter['sentences'][0]['text'], '门厅')
        self.assertEqual(good['edit_facts'], [{'op': 'resegment', 'chapter': 'C1', 'segments': [1, 3]}])

    def test_v2_cross_chapter_range(self):
        _, fixed = self.prepare()
        self.error(422, 'invalid_range', 'POST', '/issue', {
            'frozen_id': fixed['frozen_id'], 'start': {'chapter': 'C1', 'index': 3},
            'end': {'chapter': 'C2', 'index': 1},
        })
        self.assertEqual(self.count('briefs'), 0)

    def test_v2_empty_and_outside_ranges(self):
        _, fixed = self.prepare()
        for chapter, start, end in [('C1', 1, 1), ('C1', 2, 1), ('C1', 3, 5), ('C9', 0, 1)]:
            with self.subTest(chapter=chapter, start=start, end=end):
                self.error(422, 'invalid_range', 'POST', '/issue', {
                    'frozen_id': fixed['frozen_id'], 'start': {'chapter': chapter, 'index': start},
                    'end': {'chapter': chapter, 'index': end},
                })
        self.assertEqual(self.count('briefs'), 0)

    def test_freeze_requires_the_revision_owner(self):
        revision, fixed = self.prepare()
        self.prepare(draft_id='another')
        self.error(422, 'wrong_draft_revision', 'POST', '/freeze', {
            'draft_id': 'another', 'revision_id': revision['revision_id'],
        })
        self.assertEqual(self.count('frozen_scripts'), 2)
        self.assertEqual(self.client.get(f"/fixed/{fixed['frozen_id']}"), fixed)
