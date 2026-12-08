import {
  Activity,
  ArrowRight,
  ArrowUpRight,
  BadgeDollarSign,
  Check,
  CloudCog,
  GitBranch,
  LockKeyhole,
  Rocket,
  ScanLine,
  ServerCog,
  ShieldCheck,
  Terminal,
} from "lucide-react";
import { Link } from "react-router-dom";
import { useAuth } from "../app/auth";
import { Brand } from "../components/Brand";

const gates = [
  { name: "terraform validate", detail: "Provider-locked root module" },
  { name: "tflint", detail: "Provider and naming policy" },
  { name: "checkov", detail: "Terraform security scan" },
  { name: "structural gate", detail: "Keys, SSH, names, tags" },
];

export function LandingPage() {
  const { user } = useAuth();
  const primary = user ? "/projects" : "/signup";

  return (
    <div className="public-page">
      <header className="public-nav">
        <Brand tone="on-dark" />
        <nav className="public-nav-links" aria-label="Product">
          <a href="#how">How it works</a>
          <a href="#gates">The gate</a>
          <a href="#aws">New to AWS</a>
        </nav>
        <div className="public-nav-actions">
          {user ? (
            <Link className="public-button public-button-on-dark" to="/projects">
              Open workspace <ArrowRight size={15} aria-hidden="true" />
            </Link>
          ) : (
            <>
              <Link className="public-link" to="/login">Sign in</Link>
              <Link className="public-button public-button-on-dark" to="/signup">
                Get started <ArrowRight size={15} aria-hidden="true" />
              </Link>
            </>
          )}
        </div>
      </header>

      <main>
        <section className="public-hero" aria-labelledby="hero-title">
          <div className="public-hero-grid">
            <div className="public-hero-copy">
              <span className="public-kicker">
                <span className="kicker-pulse" aria-hidden="true" />
                BYO-AWS · deterministic delivery
              </span>
              <h1 id="hero-title">
                Your backend. Your AWS.
                <span> A deployment you can prove.</span>
              </h1>
              <p className="public-lede">
                CloudForge reads your repository, compiles a Terraform stack in your own account,
                and stops at every gate before a single AWS resource changes.
              </p>
              <div className="public-hero-actions">
                <Link className="public-button public-button-accent" to={primary}>
                  {user ? "Open your workspace" : "Start with $100 AWS credit path"}
                  <ArrowRight size={16} aria-hidden="true" />
                </Link>
                <a className="public-button public-button-ghost" href="#how">
                  See the three-step flow
                </a>
              </div>
              <ul className="public-proof">
                <li><LockKeyhole size={14} aria-hidden="true" /> No shared cloud credentials</li>
                <li><ShieldCheck size={14} aria-hidden="true" /> Revoke access by deleting one stack</li>
                <li><BadgeDollarSign size={14} aria-hidden="true" /> Cost checked before deploy</li>
              </ul>
            </div>

            <div className="product-window" aria-label="CloudForge deployment preview">
              <div className="product-chrome">
                <span className="window-dots" aria-hidden="true"><i /><i /><i /></span>
                <span className="product-url">cloudforge / deployments / payments-api</span>
                <span className="product-live"><i aria-hidden="true" /> plan ready</span>
              </div>
              <div className="product-body">
                <section className="product-pane product-repo">
                  <div className="pane-head">
                    <span className="pane-icon"><GitBranch size={14} aria-hidden="true" /></span>
                    <span>
                      <strong>payments-api</strong>
                      <small>main · FastAPI · 4 routes</small>
                    </span>
                  </div>
                  <div className="repo-diff" aria-hidden="true">
                    <span className="diff-line diff-add">+ route /v1/charge</span>
                    <span className="diff-line diff-add">+ route /v1/refund</span>
                    <span className="diff-line">  framework fastapi</span>
                    <span className="diff-line">  port 8000</span>
                  </div>
                  <div className="pane-stat">
                    <span>Route weights</span>
                    <strong>calibrated</strong>
                  </div>
                </section>

                <section className="product-pane product-gates">
                  <p className="pane-label">Validation gate</p>
                  <ul>
                    {gates.map((gate) => (
                      <li key={gate.name}>
                        <span className="gate-check"><Check size={11} aria-hidden="true" /></span>
                        <span>
                          <strong>{gate.name}</strong>
                          <small>{gate.detail}</small>
                        </span>
                        <em>pass</em>
                      </li>
                    ))}
                  </ul>
                  <div className="gate-structural">
                    <ScanLine size={14} aria-hidden="true" />
                    <span>No public SSH · no hardcoded keys · <code>cloudforge-*</code></span>
                  </div>
                </section>

                <section className="product-pane product-target">
                  <p className="pane-label">Deploy target</p>
                  <div className="target-region">
                    <span className="aws-mark" aria-hidden="true">aws</span>
                    <span><strong>ap-southeast-2</strong><small>Customer account</small></span>
                  </div>
                  <div className="target-stats">
                    <span><small>Fargate</small><strong>0.25 vCPU · 512 MiB</strong></span>
                    <span><small>Est. monthly</small><strong>$35.48</strong></span>
                  </div>
                  <div className="credit-meter">
                    <div className="credit-row"><span>$100 starter credit</span><strong>64% left</strong></div>
                    <div className="credit-track"><span /></div>
                  </div>
                  <div className="target-status">
                    <span className="status-dot" aria-hidden="true" />
                    <span><strong>Dry run complete</strong><small>Live deploy is one click away</small></span>
                  </div>
                </section>
              </div>
              <div className="product-terminal" aria-hidden="true">
                <span className="terminal-prompt">›</span>
                <span className="terminal-type">terraform apply -auto-approve</span>
                <span className="terminal-state"><Activity size={12} /> 13 resources · 0 drift</span>
              </div>
            </div>
          </div>
        </section>

        <section className="public-section public-steps" id="how">
          <div className="public-section-head">
            <p className="public-kicker">Three connections</p>
            <h2>From repository to your account, without a shared control plane.</h2>
            <p>Each step leaves an artifact you can inspect. Nothing reaches your AWS account until the plan has passed.</p>
          </div>
          <div className="step-grid">
            <article className="step-card">
              <span className="step-index">01</span>
              <span className="step-icon"><CloudCog size={22} aria-hidden="true" /></span>
              <h3>Connect AWS</h3>
              <p>Launch a scoped CloudFormation role, hand CloudForge an ExternalId, and keep the root keys where they belong — with you.</p>
              <span className="step-detail">sts:AssumeRole · revoke anytime</span>
            </article>
            <article className="step-card">
              <span className="step-index">02</span>
              <span className="step-icon"><GitBranch size={22} aria-hidden="true" /></span>
              <h3>Connect repo</h3>
              <p>Point at a FastAPI, Flask, or Express API. CloudForge reads routes, environment keys, and runtime needs without changing your code.</p>
              <span className="step-detail">AST route intelligence · no LLM edits</span>
            </article>
            <article className="step-card">
              <span className="step-index">03</span>
              <span className="step-icon"><Rocket size={22} aria-hidden="true" /></span>
              <h3>Deploy with proof</h3>
              <p>Preview the deterministic Terraform, pass the validation gate, then build, push, and launch on ECS Fargate with a public ALB.</p>
              <span className="step-detail">Plan · validate · apply · inspect</span>
            </article>
          </div>
        </section>

        <section className="public-section public-gates" id="gates">
          <div className="gate-copy">
            <p className="public-kicker">The gate is the product</p>
            <h2>A deployment that cannot skip its own evidence.</h2>
            <p>
              The generated root module is pinned to <code>hashicorp/aws ~&gt; 6.0</code>. CloudForge runs
              Terraform validation, optional tflint and Checkov, then a built-in structural policy check
              that always runs.
            </p>
            <ul className="gate-list">
              <li><Check size={14} aria-hidden="true" /> Provider constraint, resource names, and required tags</li>
              <li><Check size={14} aria-hidden="true" /> No hardcoded AWS keys and no port 22 exposed to the internet</li>
              <li><Check size={14} aria-hidden="true" /> Fargate CPU/memory normalized to valid pairs before apply</li>
              <li><Check size={14} aria-hidden="true" /> Monthly cost estimated against the $100 starter-credit path</li>
            </ul>
            <Link className="public-text-link" to={primary}>
              {user ? "Open the deployment studio" : "Create your workspace"} <ArrowRight size={15} aria-hidden="true" />
            </Link>
          </div>
          <div className="gate-visual" aria-label="Validation gate output">
            <div className="gate-visual-head">
              <span><Terminal size={15} aria-hidden="true" /> validation-report.json</span>
              <span className="gate-visual-status">passed</span>
            </div>
            <pre className="gate-code"><code>{`{
  "structural": {
    "aws_provider_constraint": true,
    "no_hardcoded_credentials": true,
    "no_public_ssh": true,
    "cloudforge_naming_prefix": true
  },
  "checks": {
    "terraform_init": "passed",
    "terraform_validate": "passed",
    "tflint": "passed",
    "checkov": "passed"
  },
  "resources": 13,
  "estimated_monthly_usd": 35.48,
  "within_starter_credits": true
}`}</code></pre>
          </div>
        </section>

        <section className="public-section public-aws" id="aws">
          <div className="aws-preview-card">
            <div className="aws-preview-head">
              <span className="aws-mark" aria-hidden="true">aws</span>
              <span><strong>New to AWS?</strong><small>A guided, revocable connection</small></span>
              <span className="aws-credit">$100 credits</span>
            </div>
            <ol className="aws-mini-guide">
              <li><span>1</span><div><strong>Create a free account</strong><small>Start on the Free Plan. No surprise bill unless you upgrade.</small></div></li>
              <li><span>2</span><div><strong>Turn on root MFA + a budget alert</strong><small>Protect the account and unlock onboarding credits.</small></div></li>
              <li><span>3</span><div><strong>Generate CloudForge&apos;s role</strong><small>CloudFormation creates one scoped role with an ExternalId.</small></div></li>
              <li><span>4</span><div><strong>Verify, or revoke anytime</strong><small>Delete the stack and CloudForge loses access immediately.</small></div></li>
            </ol>
          </div>
          <div className="aws-copy">
            <p className="public-kicker">Bring your own AWS</p>
            <h2>No raw access keys. No mystery bill.</h2>
            <p>
              CloudForge uses cross-account <code>sts:AssumeRole</code> with an ExternalId. You choose
              the region, launch the stack, and copy back the role ARN. Re-verify whenever you want;
              delete the stack when you are done.
            </p>
            <div className="aws-facts">
              <span><ServerCog size={15} aria-hidden="true" /> $100 instant credits</span>
              <span><ShieldCheck size={15} aria-hidden="true" /> Up to $100 more via onboarding tasks</span>
              <span><LockKeyhole size={15} aria-hidden="true" /> 6-month Free Plan path</span>
            </div>
            <Link className="public-button public-button-dark" to={user ? "/aws" : "/signup"}>
              Open the AWS connection studio <ArrowUpRight size={15} aria-hidden="true" />
            </Link>
          </div>
        </section>

        <section className="public-final">
          <div>
            <p className="public-kicker">Ready when your repo is</p>
            <h2>Ship to your own cloud with the receipts attached.</h2>
          </div>
          <div className="public-final-actions">
            <Link className="public-button public-button-accent" to={primary}>
              {user ? "Open workspace" : "Create your workspace"}
              <ArrowRight size={16} aria-hidden="true" />
            </Link>
            <Link className="public-button public-button-ghost" to="/login">Sign in</Link>
          </div>
        </section>
      </main>

      <footer className="public-footer">
        <div className="public-footer-brand">
          <Brand tone="on-dark" />
          <p>Deterministic Terraform, route intelligence, and AWS deployment evidence for small backend teams.</p>
        </div>
        <div className="public-footer-links">
          <a href="#how">How it works</a>
          <a href="#gates">Validation</a>
          <a href="#aws">AWS guide</a>
          <Link to="/admin/login">Operator console</Link>
        </div>
        <p className="public-footer-note">CloudForge is a deployment control plane. AWS charges remain your responsibility.</p>
      </footer>
    </div>
  );
}
