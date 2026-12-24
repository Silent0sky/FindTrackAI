<?php
/**
 * FindTrack AI - test result recorder.
 *
 * Every test prints machine-readable lines of the form:
 *     [PASSED]    <label>
 *     [FAILED]    <label>  (reason)
 *     [BLOCKED]   <label>  (reason - environment cannot run this test)
 *     [NOT TESTED]<label>  (reason - deliberately skipped, e.g. needs real hardware)
 *
 * BLOCKED and NOT TESTED are NOT failures: they are honest "cannot verify here"
 * outcomes that the master runner and TEST_REPORT.md preserve verbatim.
 */
declare(strict_types=1);

final class TestRecorder
{
    /** @var array<int, array{status:string,label:string,reason:string}> */
    private array $results = [];

    public function passed(string $label): void
    {
        $this->results[] = ['status' => 'PASSED', 'label' => $label, 'reason' => ''];
        echo "  [PASSED]    {$label}\n";
    }

    public function failed(string $label, string $reason = ''): void
    {
        $this->results[] = ['status' => 'FAILED', 'label' => $label, 'reason' => $reason];
        echo "  [FAILED]    {$label}" . ($reason !== '' ? "  ({$reason})" : '') . "\n";
    }

    public function blocked(string $label, string $reason): void
    {
        $this->results[] = ['status' => 'BLOCKED', 'label' => $label, 'reason' => $reason];
        echo "  [BLOCKED]   {$label}  ({$reason})\n";
    }

    public function notTested(string $label, string $reason): void
    {
        $this->results[] = ['status' => 'NOT TESTED', 'label' => $label, 'reason' => $reason];
        echo "  [NOT TESTED] {$label}  ({$reason})\n";
    }

    public function check(string $label, bool $ok, string $reason = ''): void
    {
        if ($ok) {
            $this->passed($label);
        } else {
            $this->failed($label, $reason);
        }
    }

    /** @return array<int, array{status:string,label:string,reason:string}> */
    public function all(): array
    {
        return $this->results;
    }

    public function counts(): array
    {
        $c = ['PASSED' => 0, 'FAILED' => 0, 'BLOCKED' => 0, 'NOT TESTED' => 0];
        foreach ($this->results as $r) {
            $c[$r['status']] = ($c[$r['status']] ?? 0) + 1;
        }
        return $c;
    }

    public function summaryLine(string $suite): string
    {
        $c = $this->counts();
        return sprintf(
            '%s: %d passed, %d failed, %d blocked, %d not tested',
            $suite,
            $c['PASSED'],
            $c['FAILED'],
            $c['BLOCKED'],
            $c['NOT TESTED']
        );
    }

    /** Exit code: 0 when nothing FAILED (BLOCKED/NOT TESTED are allowed). */
    public function exitCode(): int
    {
        return ($this->counts()['FAILED'] ?? 0) > 0 ? 1 : 0;
    }

    /** Persist the results as JSON for the master runner. */
    public function writeJson(string $path, string $suite): void
    {
        $payload = ['suite' => $suite, 'summary' => $this->counts(), 'results' => $this->results];
        file_put_contents($path, json_encode($payload, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES));
    }
}
