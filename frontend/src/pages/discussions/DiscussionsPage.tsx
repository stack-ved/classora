import React, { useCallback, useEffect, useState } from 'react';
import { useDemoAuth } from '../../context/DemoAuthContext';
import { useLanguage } from '../../context/LanguageContext';
import { apiClient, ApiError } from '../../services/apiClient';
import { Badge, Button, Card } from '../../components/ui';
import { ErrorBanner, InfoBanner, LoadingState } from '../../components/common/StateBanner';

const CATEGORIES = [
  'All',
  'Mathematics',
  'Science',
  'English',
  'Computer Science',
  'General Questions',
  'Assignment Discussion',
];

export default function DiscussionsPage(): React.ReactElement {
  const { actor } = useDemoAuth();
  const { t } = useLanguage();

  const isModerator = actor?.role === 'teacher' || actor?.role === 'administrator';

  const [posts, setPosts] = useState<
    Awaited<ReturnType<typeof apiClient.listDiscussionPosts>>['items']
  >([]);
  const [selectedPost, setSelectedPost] = useState<Awaited<
    ReturnType<typeof apiClient.getDiscussionPost>
  > | null>(null);
  const [reports, setReports] = useState<
    Awaited<ReturnType<typeof apiClient.listDiscussionReports>>['items']
  >([]);

  const [category, setCategory] = useState<string>('All');
  const [search, setSearch] = useState<string>('');
  const [sort, setSort] = useState<'recent' | 'popular'>('recent');
  const [showNewForm, setShowNewForm] = useState(false);
  const [showReports, setShowReports] = useState(false);

  const [newCategory, setNewCategory] = useState('Mathematics');
  const [newTitle, setNewTitle] = useState('');
  const [newContent, setNewContent] = useState('');
  const [replyText, setReplyText] = useState('');

  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadPosts = useCallback(async () => {
    if (!actor) return;
    setLoading(true);
    setError(null);
    try {
      const res = await apiClient.listDiscussionPosts(actor, {
        category: category === 'All' ? undefined : category,
        q: search.trim() || undefined,
        sort,
      });
      setPosts(res.items);
      if (isModerator) {
        const rep = await apiClient.listDiscussionReports(actor).catch(() => null);
        if (rep) setReports(rep.items);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Unable to load discussions.');
    } finally {
      setLoading(false);
    }
  }, [actor, category, search, sort, isModerator]);

  useEffect(() => {
    void loadPosts();
  }, [loadPosts]);

  const openPost = async (postId: string) => {
    if (!actor) return;
    try {
      const detail = await apiClient.getDiscussionPost(actor, postId);
      setSelectedPost(detail);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Unable to open discussion.');
    }
  };

  const handleCreatePost = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!actor || !newTitle.trim() || !newContent.trim()) return;
    setSubmitting(true);
    setError(null);
    try {
      await apiClient.createDiscussionPost(actor, {
        category: newCategory,
        title: newTitle.trim(),
        content: newContent.trim(),
        author_display_name: actor.label,
      });
      setNewTitle('');
      setNewContent('');
      setShowNewForm(false);
      setNotice('Discussion post published.');
      await loadPosts();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Unable to create post.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleAddReply = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!actor || !selectedPost || !replyText.trim()) return;
    setSubmitting(true);
    setError(null);
    try {
      await apiClient.replyToDiscussionPost(actor, selectedPost.post_id, {
        content: replyText.trim(),
        author_display_name: actor.label,
      });
      setReplyText('');
      await openPost(selectedPost.post_id);
      await loadPosts();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Unable to post reply.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleReaction = async (postId: string) => {
    if (!actor) return;
    try {
      await apiClient.toggleDiscussionReaction(actor, postId);
      await loadPosts();
      if (selectedPost?.post_id === postId) {
        await openPost(postId);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Could not update reaction.');
    }
  };

  const handleReport = async (postId: string) => {
    if (!actor) return;
    try {
      await apiClient.reportDiscussionPost(actor, postId, 'Reported for moderator review');
      setNotice('Post reported to teachers and school administrators.');
      await loadPosts();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Could not report post.');
    }
  };

  const handleModerate = async (postId: string, payload: { is_pinned?: boolean; is_hidden?: boolean }) => {
    if (!actor) return;
    try {
      await apiClient.moderateDiscussionPost(actor, postId, payload);
      setNotice('Moderation action saved.');
      await loadPosts();
      if (selectedPost?.post_id === postId) {
        await openPost(postId);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Moderation failed.');
    }
  };

  return (
    <div style={{ display: 'grid', gap: 'var(--space-5)' }}>
      <div className="nm-page-header">
        <div>
          <h1 style={{ margin: 0 }}>{t('discussions.title', 'Student Discussions')}</h1>
          <p style={{ margin: 0 }}>{t('discussions.subtitle')}</p>
        </div>
        <div className="nm-actions" style={{ flexWrap: 'wrap' }}>
          {isModerator && (
            <Button
              size="sm"
              variant={showReports ? 'primary' : 'secondary'}
              onClick={() => setShowReports((v) => !v)}
            >
              Reported Content ({reports.filter((r) => r.status === 'open').length})
            </Button>
          )}
          <Button size="sm" variant="primary" onClick={() => setShowNewForm((v) => !v)}>
            + {t('discussions.newPost', 'New Discussion')}
          </Button>
        </div>
      </div>

      {error && <ErrorBanner message={error} onRetry={() => void loadPosts()} />}
      {notice && <InfoBanner title="Notice" message={notice} />}

      {/* Create New Post Form */}
      {showNewForm && (
        <Card title="Start an Academic Discussion" subtitle="Only your display name and role are shown — private emails and phone numbers are never exposed.">
          <form onSubmit={(e) => void handleCreatePost(e)} style={{ display: 'grid', gap: '0.8rem' }}>
            <div className="ud-grid-2">
              <div>
                <label htmlFor="disc-cat" style={{ display: 'block', fontSize: '0.84rem', fontWeight: 600, marginBottom: '0.25rem' }}>
                  Subject Category *
                </label>
                <select
                  id="disc-cat"
                  className="nm-select"
                  value={newCategory}
                  onChange={(e) => setNewCategory(e.target.value)}
                >
                  {CATEGORIES.filter((c) => c !== 'All').map((c) => (
                    <option key={c} value={c}>{c}</option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="disc-title" style={{ display: 'block', fontSize: '0.84rem', fontWeight: 600, marginBottom: '0.25rem' }}>
                  Question or Topic Title *
                </label>
                <input
                  id="disc-title"
                  className="nm-input__field"
                  placeholder="e.g. How do we find the discriminant of 2x² + 3x - 5 = 0?"
                  value={newTitle}
                  onChange={(e) => setNewTitle(e.target.value)}
                  required
                />
              </div>
            </div>
            <div>
              <label htmlFor="disc-body" style={{ display: 'block', fontSize: '0.84rem', fontWeight: 600, marginBottom: '0.25rem' }}>
                Details *
              </label>
              <textarea
                id="disc-body"
                rows={3}
                className="nm-textarea"
                placeholder="Explain your question or share what you tried so classmates and teachers can help..."
                value={newContent}
                onChange={(e) => setNewContent(e.target.value)}
                required
              />
            </div>
            <div className="nm-actions">
              <Button type="submit" variant="primary" size="sm" disabled={submitting}>
                {submitting ? 'Publishing...' : 'Post Discussion'}
              </Button>
              <Button type="button" variant="secondary" size="sm" onClick={() => setShowNewForm(false)}>
                Cancel
              </Button>
            </div>
          </form>
        </Card>
      )}

      {/* Moderator Reported Queue */}
      {isModerator && showReports && (
        <Card title="Reported Discussion Content" subtitle="Review flagged posts and hide inappropriate content if necessary.">
          {reports.length === 0 ? (
            <p className="nm-muted" style={{ margin: 0 }}>No reported posts.</p>
          ) : (
            <div style={{ display: 'grid', gap: '0.7rem' }}>
              {reports.map((rep) => (
                <div key={rep.report_id} style={{ padding: '0.85rem', borderRadius: '12px', border: '1px solid var(--color-border)' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.5rem' }}>
                    <strong>{rep.post_title}</strong>
                    <Badge variant={rep.status === 'open' ? 'warning' : 'success'} size="sm">{rep.status}</Badge>
                  </div>
                  <div className="nm-muted" style={{ fontSize: '0.82rem', margin: '0.25rem 0 0.5rem' }}>
                    {rep.post_category} &middot; Author: {rep.post_author} &middot; Reason: {rep.reason}
                  </div>
                  {rep.status === 'open' && actor && (
                    <div className="nm-actions">
                      <Button
                        size="sm"
                        variant="primary"
                        onClick={() =>
                          void apiClient
                            .resolveDiscussionReport(actor, rep.report_id, {
                              status: 'resolved',
                              hide_post: true,
                              resolution_note: 'Hidden by moderator',
                            })
                            .then(() => loadPosts())
                        }
                      >
                        Hide Post &amp; Resolve
                      </Button>
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() =>
                          void apiClient
                            .resolveDiscussionReport(actor, rep.report_id, {
                              status: 'dismissed',
                              hide_post: false,
                              resolution_note: 'Dismissed',
                            })
                            .then(() => loadPosts())
                        }
                      >
                        Dismiss Report
                      </Button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </Card>
      )}

      {/* Search & Category Filter Bar */}
      <Card>
        <div style={{ display: 'grid', gap: '0.75rem' }}>
          <div style={{ display: 'flex', gap: '0.6rem', flexWrap: 'wrap', alignItems: 'center' }}>
            <input
              type="search"
              className="nm-input__field"
              style={{ flex: '1 1 240px' }}
              placeholder={t('discussions.searchPlaceholder')}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <Button size="sm" variant={sort === 'recent' ? 'primary' : 'secondary'} onClick={() => setSort('recent')}>
              Recent
            </Button>
            <Button size="sm" variant={sort === 'popular' ? 'primary' : 'secondary'} onClick={() => setSort('popular')}>
              Popular
            </Button>
          </div>
          <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap' }}>
            {CATEGORIES.map((c) => (
              <Button
                key={c}
                size="sm"
                variant={category === c ? 'primary' : 'secondary'}
                onClick={() => setCategory(c)}
              >
                {c}
              </Button>
            ))}
          </div>
        </div>
      </Card>

      {loading && posts.length === 0 ? (
        <LoadingState message="Loading discussions..." />
      ) : (
        <div className="ud-grid-2" style={{ alignItems: 'start' }}>
          {/* Discussion Feed */}
          <div style={{ display: 'grid', gap: '0.85rem' }}>
            {posts.length === 0 ? (
              <Card title="No Discussions Yet" subtitle="Be the first to ask a question or start a topic!">
                <p className="nm-muted" style={{ margin: 0 }}>
                  Click &ldquo;New Discussion&rdquo; above to ask a question or share an explanation.
                </p>
              </Card>
            ) : (
              posts.map((p) => (
                <Card key={p.post_id}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.4rem', marginBottom: '0.4rem' }}>
                    <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap' }}>
                      <Badge variant="default" size="sm">{p.category}</Badge>
                      {p.is_pinned && <Badge variant="success" size="sm">Pinned</Badge>}
                      {p.is_hidden && <Badge variant="error" size="sm">Hidden</Badge>}
                    </div>
                    <span className="nm-muted" style={{ fontSize: '0.78rem' }}>{p.created_at.slice(0, 10)}</span>
                  </div>

                  <h3 style={{ margin: '0 0 0.35rem', fontSize: '1.05rem', cursor: 'pointer' }} onClick={() => void openPost(p.post_id)}>
                    {p.title}
                  </h3>
                  <p style={{ margin: '0 0 0.65rem', fontSize: '0.88rem', color: 'var(--color-text-muted)' }}>
                    {p.content.slice(0, 180)}{p.content.length > 180 ? '...' : ''}
                  </p>

                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem', fontSize: '0.8rem' }}>
                    <span>
                      <strong>{p.author_display_name}</strong> ({p.author_role}) &middot; {p.reply_count} replies
                    </span>
                    <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap' }}>
                      <Button size="sm" variant={p.user_reacted ? 'primary' : 'secondary'} onClick={() => void handleReaction(p.post_id)}>
                        {t('discussions.helpful', 'Helpful')} ({p.reaction_count})
                      </Button>
                      <Button size="sm" variant="secondary" onClick={() => void openPost(p.post_id)}>
                        Open Thread
                      </Button>
                      {isModerator && (
                        <>
                          <Button size="sm" variant="secondary" onClick={() => void handleModerate(p.post_id, { is_pinned: !p.is_pinned })}>
                            {p.is_pinned ? 'Unpin' : 'Pin'}
                          </Button>
                          <Button size="sm" variant="secondary" onClick={() => void handleModerate(p.post_id, { is_hidden: !p.is_hidden })}>
                            {p.is_hidden ? 'Restore' : 'Hide'}
                          </Button>
                        </>
                      )}
                    </div>
                  </div>
                </Card>
              ))
            )}
          </div>

          {/* Selected Thread Detail & Replies */}
          {selectedPost && (
            <Card
              title={selectedPost.title}
              subtitle={`${selectedPost.category} · By ${selectedPost.author_display_name} (${selectedPost.author_role}) · ${selectedPost.created_at.slice(0, 10)}`}
            >
              <p style={{ margin: '0 0 0.85rem', whiteSpace: 'pre-wrap' }}>{selectedPost.content}</p>

              <div className="nm-actions" style={{ marginBottom: '1rem' }}>
                <Button size="sm" variant={selectedPost.user_reacted ? 'primary' : 'secondary'} onClick={() => void handleReaction(selectedPost.post_id)}>
                  {t('discussions.helpful', 'Helpful')} ({selectedPost.reaction_count})
                </Button>
                <Button size="sm" variant="secondary" onClick={() => void handleReport(selectedPost.post_id)}>
                  {t('discussions.report', 'Report')}
                </Button>
              </div>

              <div style={{ display: 'grid', gap: '0.65rem', marginBottom: '1rem' }}>
                <strong style={{ fontSize: '0.88rem' }}>Replies ({selectedPost.replies.length})</strong>
                {selectedPost.replies.map((r) => (
                  <div
                    key={r.reply_id}
                    style={{
                      padding: '0.75rem 0.9rem',
                      borderRadius: '12px',
                      border: r.is_pinned ? '1px solid var(--color-success-border)' : '1px solid var(--color-border)',
                      background: r.is_pinned ? 'var(--color-success-bg)' : 'var(--color-surface-hover)',
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.8rem', marginBottom: '0.25rem' }}>
                      <span>
                        <strong>{r.author_display_name}</strong> ({r.author_role})
                        {r.is_pinned && <> &middot; <Badge variant="success" size="sm">Pinned Explanation</Badge></>}
                      </span>
                      <span className="nm-muted">{r.created_at.slice(0, 10)}</span>
                    </div>
                    <p style={{ margin: 0, fontSize: '0.88rem' }}>{r.content}</p>
                  </div>
                ))}
              </div>

              <form onSubmit={(e) => void handleAddReply(e)} style={{ display: 'grid', gap: '0.55rem' }}>
                <textarea
                  rows={2}
                  className="nm-textarea"
                  placeholder={t('discussions.replyPlaceholder')}
                  value={replyText}
                  onChange={(e) => setReplyText(e.target.value)}
                  required
                />
                <Button type="submit" variant="primary" size="sm" disabled={submitting}>
                  {submitting ? 'Sending...' : 'Post Reply'}
                </Button>
              </form>
            </Card>
          )}
        </div>
      )}
    </div>
  );
}
