#!/usr/bin/env ruby

require "digest"
require "fileutils"
require "json"
require "pathname"
require "time"
require "uri"
require "yaml"

CONFIG_PATH = File.expand_path("../workflow-stage-config.yaml", __dir__)
CONFIG_DIR = File.dirname(CONFIG_PATH)
TERMINALS = %w[done halt].freeze
STATUS_FORMATS = %w[json markdown].freeze
COMMAND_ALLOWED_OPTIONS = {
  "validate" => [],
  "validate-skills" => [],
  "status" => %i[record_dir format],
  "next-input" => %i[record_dir base_dir candidate_files candidate_manifest],
  "candidate-manifest" => %i[base_dir],
  "enter" => %i[record_dir verify_candidate base_dir],
  "finish" => %i[record_dir verify_candidate base_dir]
}.freeze
VALUE_OPTIONS = {
  "--record-dir" => [:record_dir, "a directory path", false],
  "--base-dir" => [:base_dir, "a directory path", false],
  "--candidate-file" => [:candidate_files, "a file path", true],
  "--candidate-manifest" => [:candidate_manifest, "a path or '-'", false],
  "--format" => [:format, "json or markdown", false]
}.freeze
USAGE = "usage: workflow_stage.rb validate | validate-skills | " \
        "status --record-dir DIR [--format json|markdown] | " \
        "next-input --record-dir DIR [--candidate-manifest PATH|- | [--base-dir DIR] --candidate-file FILE...] | " \
        "candidate-manifest [--base-dir DIR] FILE... | " \
        "enter PLAYBOOK STEP [--record-dir DIR] [--verify-candidate] [--base-dir DIR] | " \
        "finish PLAYBOOK STEP [--record-dir DIR] [--verify-candidate] [--base-dir DIR]"

def check(condition, message)
  raise ArgumentError, message unless condition
end

def skill_specs(track)
  methods = track.fetch("methods", [])
  check(methods.is_a?(Array) && methods.all? { |method| method.is_a?(Hash) },
        "methods must be an array of objects")
  [track, *methods]
end

def validate_config(config)
  check(config.fetch("version") == 1, "unsupported config version")
  stages = config.fetch("stages")
  stages.each do |name, stage|
    tracks = stage.fetch("tracks")
    ids = tracks.map { |track| track.fetch("id") }
    check(ids.uniq == ids, "#{name}: duplicate track ID")
    tracks.flat_map { |track| skill_specs(track) }.each do |spec|
      condition = spec.fetch("when")
      check(condition.is_a?(String) && condition.match?(/\A[a-z][a-z0-9_]*\z/), "#{name}: invalid track trigger")
      reference = spec.fetch("skill")
      check(reference.is_a?(String) && reference.match?(%r{\A[a-z0-9-]+/[a-z0-9-]+\z}), "#{name}: invalid skill reference")
    end
  end
  bindings = config.fetch("skill_bindings", {})
  check(bindings.is_a?(Hash), "skill_bindings must be an object")
  specs = stages.values.flat_map { |stage| stage.fetch("tracks") }.flat_map { |track| skill_specs(track) }
  bindings.each_key do |reference|
    check(specs.any? { |spec| spec.fetch("skill") == reference },
          "binding for unconfigured Skill: #{reference}")
    check_binding(bindings[reference], reference)
  end
  if config.key?("adapter_rules")
    adapter_rules = config["adapter_rules"]
    check(adapter_rules.is_a?(Hash), "adapter_rules must be an object")
    namespaces = specs.map { |spec| spec.fetch("skill").split("/", 2).first }.uniq
    adapter_rules.each do |namespace, rules|
      check(namespace.is_a?(String) && namespaces.include?(namespace),
            "adapter_rules for unconfigured Skill namespace: #{namespace}")
      check(rules.is_a?(Array) && !rules.empty? && rules.all? { |rule| rule.is_a?(String) && !rule.strip.empty? },
            "adapter_rules/#{namespace}: expected a nonempty array of strings")
    end
  end
  config.fetch("playbooks").each do |name, playbook|
    steps = playbook.fetch("steps")
    verify_index = steps.index("verify")
    post_verify = verify_index ? steps[verify_index + 1] : nil
    valid_sequence = steps.uniq == steps && verify_index && verify_index > 0 &&
                     (verify_index == steps.length - 1 ||
                      (verify_index == steps.length - 2 && post_verify == "deliver"))
    check(valid_sequence, "#{name}: invalid step sequence")
    check((steps & TERMINALS).empty?, "#{name}: reserved step name")
    triggers = playbook.fetch("triggers", {})
    check(triggers.is_a?(Hash), "#{name}: triggers must be an object")
    used_triggers = steps.flat_map do |step|
      tracks = stages[step]&.fetch("tracks") || []
      tracks.flat_map { |track| skill_specs(track).map { |spec| spec.fetch("when") } }
    end.uniq - ["always"]
    missing_triggers = used_triggers - triggers.keys
    check(missing_triggers.empty?, "#{name}: missing triggers: #{missing_triggers.join(', ')}")
    unknown_triggers = triggers.keys - used_triggers
    check(unknown_triggers.empty?, "#{name}: unused triggers: #{unknown_triggers.join(', ')}")
    triggers.each do |condition, labels|
      check(labels.is_a?(Array) && !labels.empty? && labels.all? { |label| label.is_a?(String) && !label.strip.empty? },
            "#{name}/#{condition}: expected a nonempty array of risk labels")
    end
    available = []
    steps.each do |step|
      stage = stages[step]
      if stage
        missing = stage.fetch("inputs") - available
        check(missing.empty?, "#{name}/#{step}: missing upstream producers: #{missing.join(', ')}")
      end
      output = stage ? stage.fetch("output") : playbook.fetch("produces").fetch(step)
      check(!available.include?(output), "#{name}: duplicate producer for #{output}")
      available << output
    end

    if post_verify == "deliver"
      deliver_stage = stages["deliver"]
      check(deliver_stage, "#{name}: deliver step requires stages.deliver")
      deliver_inputs = deliver_stage.fetch("inputs")
      check(deliver_inputs.include?("candidate") && deliver_inputs.include?("verification_record"),
            "#{name}: deliver stage must consume candidate and verification_record")
    end

    routes = playbook.fetch("on_verify")
    check(routes.keys.sort == stages.fetch("verify").fetch("outcomes").sort,
          "#{name}: verify routes must cover exactly the configured outcomes")
    expected_pass = post_verify || "done"
    check(routes["pass"] == expected_pass && routes["blocked"] == "halt",
          "#{name}: pass must route to #{expected_pass} and blocked to halt")
    routes.each do |outcome, target|
      next if %w[pass blocked].include?(outcome)

      check(steps[0...verify_index].include?(target), "#{name}/#{outcome}: invalid rollback target #{target}")
    end
  end
end

def artifact(artifacts, name, fields)
  value = artifacts.fetch(name) { raise ArgumentError, "missing artifact: #{name}" }
  check(value.is_a?(Hash), "#{name}: expected an object")
  missing = fields.reject { |key| value.key?(key) && !value[key].nil? }
  check(missing.empty?, "#{name}: missing fields: #{missing.join(', ')}")
  value
end

def check_binding(path, reference)
  check(path.is_a?(String) && !path.strip.empty? && File.basename(path) == "SKILL.md",
        "expected a SKILL.md binding for #{reference}")
end

def resolve_calls(tracks, bindings)
  check(bindings.is_a?(Hash), "skill_bindings must be an object")
  tracks.map do |track|
    reference = track.fetch("skill")
    binding = bindings.fetch(reference) { raise ArgumentError, "missing SKILL.md binding: #{reference}" }
    check_binding(binding, reference)
    path = File.expand_path(binding, CONFIG_DIR)
    check(File.file?(path) && File.readable?(path),
          "unreadable SKILL.md for #{reference}: #{binding}")
    resolved = File.realpath(path)
    check(File.basename(resolved) == "SKILL.md", "invalid skill file for #{reference}")
    track.merge("invocation" => {
      "method" => "read_skill_file",
      "path" => resolved,
      "resource_dir" => File.dirname(resolved)
    })
  end
end

def parse_args(argv)
  positional = []
  options = {}
  index = 0
  stop_options = false
  while index < argv.length
    arg = argv[index]
    if stop_options || !arg.start_with?("-")
      positional << arg
    elsif arg == "--"
      stop_options = true
    elsif arg == "--verify-candidate"
      options[:verify_candidate] = true
    else
      flag, value = arg.include?("=") ? arg.split("=", 2) : [arg, nil]
      spec = VALUE_OPTIONS[flag]
      raise ArgumentError, "unknown option: #{arg}" unless spec

      key, expected, repeatable = spec
      unless arg.include?("=")
        value = argv[index + 1]
        index += 1
      end
      check(value && !value.strip.empty?, "#{flag} requires #{expected}")
      repeatable ? ((options[key] ||= []) << value) : (options[key] = value)
    end
    index += 1
  end
  [positional, options]
end

def deep_copy(value)
  case value
  when Hash then value.each_with_object({}) { |(k, v), out| out[k.is_a?(String) ? k.dup : k] = deep_copy(v) }
  when Array then value.map { |v| deep_copy(v) }
  when String then value.dup
  else value
  end
end

def load_candidate_manifest_json(path)
  raw = if path == "-"
          $stdin.read
        else
          check(File.file?(path) && File.readable?(path), "unreadable candidate manifest: #{path}")
          File.read(path)
        end
  parsed = JSON.parse(raw)
  check(parsed.is_a?(Hash), "candidate_manifest: expected an object")
  check(!parsed.key?("ok") || parsed["ok"] == true, "candidate_manifest: manifest receipt is not ok")
  revision = parsed["revision"]
  check(revision.is_a?(String) && !revision.strip.empty? && revision == revision.strip &&
        !revision.match?(/[\x00-\x1f\x7f]/),
        "candidate_manifest: missing or invalid revision")
  check(parsed.key?("file_sha256"), "candidate_manifest: missing file_sha256")
  validate_file_sha256_map(parsed["file_sha256"], "candidate.file_sha256")
  check_manifest_revision_consistency(
    parsed["file_sha256"], parsed, "candidate: revision does not match file_sha256 manifest"
  )
  { "revision" => revision.dup, "file_sha256" => deep_copy(parsed["file_sha256"]) }
end

def playbook_step_output(config, playbook_name, step)
  stage = config.fetch("stages")[step]
  stage ? stage.fetch("output") : config.fetch("playbooks").fetch(playbook_name).fetch("produces").fetch(step)
end

def playbook_step_inputs(config, playbook_name, step)
  stage = config.fetch("stages")[step]
  return stage.fetch("inputs") if stage

  steps = config.fetch("playbooks").fetch(playbook_name).fetch("steps")
  index = steps.index(step)
  check(index, "#{playbook_name}: unknown step #{step}")
  index.zero? ? [] : [playbook_step_output(config, playbook_name, steps[index - 1])]
end

def playbook_ordered_outputs(config, playbook_name)
  config.fetch("playbooks").fetch(playbook_name).fetch("steps").map { |step| playbook_step_output(config, playbook_name, step) }
end

def canonical_manifest_revision(file_sha256)
  payload = file_sha256.keys.sort.map { |path| "#{file_sha256.fetch(path)}  #{path}\n" }.join
  "sha256:#{Digest::SHA256.hexdigest(payload)}"
end

def validate_canonical_relative_path(rel_path, label)
  check(rel_path.is_a?(String) && !rel_path.strip.empty?, "#{label}: invalid file path")
  segments = rel_path.split("/", -1)
  valid_path = !rel_path.match?(/[\x00\r\n]/) &&
               !Pathname.new(rel_path).absolute? &&
               !rel_path.include?("\\") &&
               segments.none? { |segment| segment.empty? || segment == "." || segment == ".." }
  check(valid_path, "#{label}: path must be relative inside project: #{rel_path}")
end

def validate_file_sha256_map(map, label)
  check(map.is_a?(Hash) && !map.empty?, "#{label} must be a nonempty object")
  map.each do |rel_path, digest|
    validate_canonical_relative_path(rel_path, label)
    check(digest.is_a?(String) && digest.match?(/\A[0-9a-f]{64}\z/),
          "#{label}: invalid sha256 digest for #{rel_path}")
  end
end

def check_manifest_revision_consistency(file_sha256, candidate, message)
  revision = candidate.fetch("revision")
  return unless revision.is_a?(String) && revision.strip.match?(/\Asha256:/i)

  expected_rev = canonical_manifest_revision(file_sha256)
  check(revision == expected_rev, message)
end

def build_candidate_manifest(paths, base_dir)
  check(!paths.empty?, "candidate-manifest requires at least one file path")
  check(File.directory?(base_dir), "base_dir is not a directory: #{base_dir}")
  base_real = File.realpath(base_dir)
  base_pathname = Pathname.new(base_real)
  entries = {}
  paths.each do |input_path|
    check(input_path.is_a?(String) && !input_path.strip.empty?, "invalid candidate file path")
    full = Pathname.new(input_path).absolute? ? input_path : File.join(base_real, input_path)
    check(File.file?(full) && File.readable?(full), "unreadable candidate file: #{input_path}")
    real = File.realpath(full)
    rel = Pathname.new(real).relative_path_from(base_pathname).to_s
    check(!rel.empty? && rel != "." && rel != ".." && !rel.start_with?("../"),
          "candidate file escapes base_dir: #{input_path}")
    validate_canonical_relative_path(rel, "candidate.file_sha256")
    check(!entries.key?(rel), "duplicate candidate file: #{rel}")
    entries[rel] = Digest::SHA256.file(real).hexdigest
  end
  sorted = entries.keys.sort.to_h { |path| [path, entries.fetch(path)] }
  { revision: canonical_manifest_revision(sorted), file_sha256: sorted }
end

def verify_candidate_artifact(candidate, options)
  if candidate.key?("file_sha256")
    validate_file_sha256_map(candidate["file_sha256"], "candidate.file_sha256")
    check_manifest_revision_consistency(
      candidate["file_sha256"], candidate, "candidate: revision does not match file_sha256 manifest"
    )
  end
  return unless options[:verify_candidate]

  check(candidate.key?("file_sha256"), "candidate: missing file_sha256 for verification")
  base_dir = options[:base_dir] || CONFIG_DIR
  check(File.directory?(base_dir), "base_dir is not a directory: #{base_dir}")
  base_real = File.realpath(base_dir)
  base_pathname = Pathname.new(base_real)
  file_sha256 = candidate.fetch("file_sha256")
  file_sha256.each do |rel_path, expected_digest|
    full = File.join(base_real, rel_path)
    check(File.file?(full) && File.readable?(full), "candidate: missing or unreadable file: #{rel_path}")
    real = File.realpath(full)
    rel = Pathname.new(real).relative_path_from(base_pathname).to_s
    check(rel != ".." && !rel.start_with?("../"), "candidate: file escapes base_dir: #{rel_path}")
    actual_digest = Digest::SHA256.file(real).hexdigest
    check(actual_digest == expected_digest, "candidate: file_sha256 mismatch for #{rel_path}")
  end
end

def validate_verification_record(record, candidate)
  check(record.fetch("candidate_revision") == candidate.fetch("revision"),
        "verification_record: stale candidate revision")
  if record.key?("executor") && !record["executor"].nil?
    check(record["executor"].is_a?(String) && !record["executor"].strip.empty?,
          "verification_record: executor must be a nonempty string")
  end
  if record.key?("candidate_file_sha256") && !record["candidate_file_sha256"].nil?
    validate_file_sha256_map(record["candidate_file_sha256"], "verification_record.candidate_file_sha256")
    if candidate.key?("file_sha256")
      check(record["candidate_file_sha256"] == candidate["file_sha256"],
            "verification_record: candidate_file_sha256 mismatch")
    else
      check_manifest_revision_consistency(
        record["candidate_file_sha256"], candidate,
        "verification_record: candidate_file_sha256 does not match candidate revision"
      )
    end
  end
  return unless record.key?("reviews") && !record["reviews"].nil?

  reviews = record["reviews"]
  check(reviews.is_a?(Array) && reviews.all? { |item| item.is_a?(Hash) },
        "verification_record: reviews must be an array of objects")
  reviews.each do |review|
    executor = review["executor"]
    check(executor.is_a?(String) && !executor.strip.empty?, "verification_record.reviews: missing executor")
    rev = review["candidate_revision"]
    check(rev.is_a?(String) && !rev.strip.empty?, "verification_record.reviews: missing candidate_revision")
    check(rev == candidate.fetch("revision"), "verification_record: stale review candidate revision")
    if review.key?("candidate_file_sha256") && !review["candidate_file_sha256"].nil?
      validate_file_sha256_map(review["candidate_file_sha256"], "verification_record.reviews.candidate_file_sha256")
      if candidate.key?("file_sha256")
        check(review["candidate_file_sha256"] == candidate["file_sha256"],
              "verification_record: review candidate_file_sha256 mismatch")
      else
        check_manifest_revision_consistency(
          review["candidate_file_sha256"], candidate,
          "verification_record: review candidate_file_sha256 does not match candidate revision"
        )
      end
    end
    if review.key?("track") && !review["track"].nil?
      check(review["track"].is_a?(String) && !review["track"].strip.empty?,
            "verification_record.reviews: invalid track")
    end
    if review.key?("mode") && !review["mode"].nil?
      check(review["mode"].is_a?(String) && !review["mode"].strip.empty?,
            "verification_record.reviews: invalid mode")
    end
    if review.key?("methods") && !review["methods"].nil?
      methods = review["methods"]
      check(methods.is_a?(Array) && methods.all? { |m| m.is_a?(String) && !m.strip.empty? },
            "verification_record.reviews: methods must be an array of nonempty strings")
    end
  end
end

def validate_delivery_metadata(record)
  commit_sha = nil
  if record.key?("commit_sha") && !record["commit_sha"].nil?
    val = record["commit_sha"]
    check(val.is_a?(String) && val.match?(/\A[0-9a-fA-F]{7,64}\z/),
          "delivery_record: commit_sha must be a 7-64 character hex string")
    commit_sha = val
  end

  pr_url = nil
  if record.key?("pr_url") && !record["pr_url"].nil?
    val = record["pr_url"]
    check(val.is_a?(String) && !val.empty? && !val.match?(/[\x00-\x1f\x7f\s]/),
          "delivery_record: pr_url must be a valid http(s) URL")
    uri = begin
            URI.parse(val)
          rescue URI::InvalidURIError
            nil
          end
    valid_port = uri && (uri.port.nil? || (1..65_535).cover?(uri.port))
    valid_host = uri && uri.host.is_a?(String) && !uri.host.empty? && !%w[. ..].include?(uri.host)
    check(uri.is_a?(URI::HTTP) && valid_host && uri.userinfo.nil? && valid_port,
          "delivery_record: pr_url must be a valid http(s) URL")
    pr_url = val
  end

  { commit_sha: commit_sha, pr_url: pr_url }
end

def validate_delivery_record(record, candidate)
  check(record.fetch("candidate_revision") == candidate.fetch("revision"),
        "delivery_record: stale candidate revision")
  status = record.fetch("status")
  check(status.is_a?(String) && !status.strip.empty?,
        "delivery_record: status must be a nonempty string")
  check(record.fetch("actions").is_a?(Array),
        "delivery_record: actions must be an array")
  check(record.fetch("pending_authorizations").is_a?(Array),
        "delivery_record: pending_authorizations must be an array")
  validate_delivery_metadata(record)
  if record.key?("candidate_file_sha256") && !record["candidate_file_sha256"].nil?
    validate_file_sha256_map(record["candidate_file_sha256"], "delivery_record.candidate_file_sha256")
    if candidate.key?("file_sha256")
      check(record["candidate_file_sha256"] == candidate["file_sha256"],
            "delivery_record: candidate_file_sha256 mismatch")
    else
      check_manifest_revision_consistency(
        record["candidate_file_sha256"], candidate,
        "delivery_record: candidate_file_sha256 does not match candidate revision"
      )
    end
  end
end

def record_stage_event(record_dir, command, name, step, request_parsed, request_value, raw_input, payload)
  FileUtils.mkdir_p(record_dir)
  existing_seqs = Dir.children(record_dir).map do |entry|
    match = entry.match(/\A(\d+)-.*\.json\z/)
    next 0 unless match && File.file?(File.join(record_dir, entry))

    match[1].to_i
  end
  seq = (existing_seqs.max || 0) + 1
  step_slug = step.to_s.gsub(/[^a-zA-Z0-9_-]/, "_")
  cmd_slug = command.to_s.gsub(/[^a-zA-Z0-9_-]/, "_")
  filename = format("%03d-%s-%s.json", seq, step_slug, cmd_slug)
  ok = payload[:ok] == true
  recorded_at = Time.now.utc.iso8601
  entry = {
    "seq" => seq,
    "recorded_at" => recorded_at,
    "command" => command,
    "playbook" => name,
    "step" => step,
    "ok" => ok,
    "exit_code" => ok ? 0 : 1
  }
  if request_parsed
    entry["request"] = request_value
  else
    entry["raw_request"] = raw_input
  end
  entry["receipt"] = payload
  File.write(File.join(record_dir, filename), "#{JSON.pretty_generate(entry)}\n")

  summary = {
    "seq" => seq,
    "recorded_at" => recorded_at,
    "command" => command,
    "playbook" => name,
    "step" => step,
    "ok" => ok,
    "exit_code" => entry["exit_code"],
    "file" => filename
  }
  summary["verdict"] = payload[:verdict] if payload.key?(:verdict)
  summary["next"] = payload[:next] if payload.key?(:next)
  summary["invalidate"] = payload[:invalidate] if payload.key?(:invalidate)
  summary["error"] = payload[:error] if payload.key?(:error)
  File.open(File.join(record_dir, "index.jsonl"), "a") { |file| file.puts(JSON.generate(summary)) }
end

def parse_iso8601(value)
  return nil unless value.is_a?(String) && !value.strip.empty?

  Time.iso8601(value)
rescue ArgumentError
  nil
end

def prune_completed_steps(completed_steps, playbook_steps, cutoff)
  completed_steps.reject! do |done_step|
    step_order = playbook_steps.index(done_step)
    step_order && step_order >= cutoff
  end
end

def load_stage_records(record_dir, config)
  check(File.directory?(record_dir), "record_dir is not a directory: #{record_dir}")
  record_dir_pathname = Pathname.new(File.realpath(record_dir))
  numbered = Dir.children(record_dir).each_with_object([]) do |entry, items|
    match = entry.match(/\A(\d+)-.*\.json\z/)
    path = File.join(record_dir, entry)
    next unless match && File.file?(path)

    real = File.realpath(path)
    rel = Pathname.new(real).relative_path_from(record_dir_pathname).to_s
    check(rel != ".." && !rel.start_with?("../"), "stage record escapes record_dir: #{entry}")
    items << [match[1].to_i, entry, real]
  end.sort_by { |seq, entry, _| [seq, entry] }
  check(!numbered.empty?, "no stage records found in #{record_dir}")

  seen_seqs = {}
  dir_playbook = nil
  playbooks = config.fetch("playbooks")
  verify_outcomes = config.dig("stages", "verify", "outcomes") || []

  numbered.each_with_index.map do |(file_seq, entry, path), idx|
    check(file_seq >= 1, "invalid stage record sequence: #{entry}")
    check(!seen_seqs.key?(file_seq), "duplicate stage record sequence: #{file_seq}")
    seen_seqs[file_seq] = true
    check(file_seq == idx + 1, "missing stage record sequence: expected #{idx + 1}, got #{file_seq}")

    parsed = JSON.parse(File.read(path))
    check(parsed.is_a?(Hash), "invalid stage record: #{entry}")
    check(parsed["seq"].is_a?(Integer) && parsed["seq"] == file_seq,
          "out-of-order stage record sequence in #{entry}: expected #{file_seq}, got #{parsed['seq'].inspect}")

    command = parsed["command"]
    ok = parsed["ok"]
    receipt = parsed["receipt"]
    pb = parsed["playbook"]
    step = parsed["step"]
    check(%w[enter finish].include?(command), "invalid stage record: #{entry} (invalid command)")
    check(ok == true || ok == false, "invalid stage record: #{entry} (ok must be boolean)")
    check(receipt.is_a?(Hash) && receipt["ok"] == ok, "invalid stage record: #{entry} (invalid receipt)")
    check(pb.is_a?(String) && step.is_a?(String), "invalid stage record: #{entry} (missing playbook or step)")

    if ok
      check(!pb.strip.empty? && !step.strip.empty?, "invalid stage record: #{entry} (missing playbook or step)")
      check(playbooks.key?(pb), "unknown playbook in record_dir: #{pb}")
    end
    if ok || playbooks.key?(pb)
      dir_playbook ||= pb
      check(pb == dir_playbook, "mixed playbooks in record_dir: #{dir_playbook} and #{pb}")
    end

    if ok
      steps = playbooks.fetch(pb).fetch("steps")
      check(steps.include?(step), "unknown step #{step} for playbook #{pb} in #{entry}")
      req = parsed["request"]
      check(req.is_a?(Hash) && req["artifacts"].is_a?(Hash),
            "invalid stage record: #{entry} (missing request.artifacts)")
      check(receipt["step"] == step, "invalid stage record: #{entry} (receipt step mismatch)")
      if command == "enter"
        check(receipt["tracks"].is_a?(Array) && receipt["inputs"].is_a?(Array) &&
              receipt["output"].is_a?(String) && !receipt["output"].strip.empty?,
              "invalid stage record: #{entry} (invalid enter receipt)")
      else
        inv = receipt["invalidate"]
        check(receipt["next"].is_a?(String) && (steps + TERMINALS).include?(receipt["next"]) &&
              inv.is_a?(Array) && inv.all? { |item| item.is_a?(String) && !item.strip.empty? },
              "invalid stage record: #{entry} (invalid finish receipt)")
        if step == "verify"
          check(receipt["verdict"].is_a?(String) && verify_outcomes.include?(receipt["verdict"]),
                "invalid stage record: #{entry} (missing or invalid verify verdict)")
        end
      end
    else
      check(receipt["error"].is_a?(String) && !receipt["error"].strip.empty?,
            "invalid stage record: #{entry} (missing error in failed receipt)")
    end

    parsed
  end
end

def replay_record_dir(record_dir, config)
  records = load_stage_records(record_dir, config)

  playbook = nil
  last_ok_command = nil
  current_step = nil
  next_step = nil
  completed_steps = []
  triggered_skills = []
  latest_verdict = nil
  effective_artifacts = {}
  latest_risks = []
  rollbacks = 0
  failed_events = 0
  has_valid_event = false

  records.each do |entry|
    if entry["ok"] != true
      failed_events += 1
      next
    end

    has_valid_event = true
    playbook = entry["playbook"]
    playbook_steps = config.fetch("playbooks").fetch(playbook).fetch("steps")
    ordered_outputs = playbook_ordered_outputs(config, playbook)
    verify_idx = playbook_steps.index("verify")
    command = entry["command"]
    step = entry["step"]
    step_idx = playbook_steps.index(step)
    receipt = entry["receipt"]
    request = entry["request"]
    req_artifacts = request["artifacts"]

    if command == "finish" && step == "deliver" &&
       req_artifacts.key?("delivery_record") && !req_artifacts["delivery_record"].nil?
      check(req_artifacts["delivery_record"].is_a?(Hash), "delivery_record: expected an object")
      validate_delivery_metadata(req_artifacts["delivery_record"])
    end

    req_artifacts.each { |key, value| effective_artifacts[key] = deep_copy(value) }
    latest_risks = deep_copy(request["risks"]) if request["risks"].is_a?(Array)

    if command == "enter"
      ordered_outputs[step_idx..-1].each { |out_key| effective_artifacts.delete(out_key) }
      prune_completed_steps(completed_steps, playbook_steps, step_idx)
      latest_verdict = nil if verify_idx && step_idx <= verify_idx
      last_ok_command = "enter"
      current_step = step
      next_step = step
      receipt["tracks"].each do |track|
        next unless track.is_a?(Hash)

        if track["when"] != "always" && track["skill"].is_a?(String)
          triggered_skills << track["skill"] unless triggered_skills.include?(track["skill"])
        end
        next unless track["methods"].is_a?(Array)

        track["methods"].each do |method|
          next unless method.is_a?(Hash) && method["skill"].is_a?(String)

          triggered_skills << method["skill"] unless triggered_skills.include?(method["skill"])
        end
      end
    elsif command == "finish"
      ordered_outputs[(step_idx + 1)..-1].each { |out_key| effective_artifacts.delete(out_key) }
      prune_completed_steps(completed_steps, playbook_steps, step_idx + 1)
      latest_verdict = nil if verify_idx && step_idx < verify_idx
      last_ok_command = "finish"
      current_step = step
      next_step = receipt["next"]
      latest_verdict = receipt["verdict"] if receipt.key?("verdict")
      invalidated = receipt["invalidate"]
      if !invalidated.empty?
        rollbacks += 1
        invalidated.each { |key| effective_artifacts.delete(key) }
        target_order = playbook_steps.index(next_step)
        prune_completed_steps(completed_steps, playbook_steps, target_order) if target_order
      else
        completed_steps << step unless completed_steps.include?(step)
      end
    end
  end

  started_at = records.first["recorded_at"]
  updated_at = records.last["recorded_at"]
  start_time = parse_iso8601(started_at)
  end_time = parse_iso8601(updated_at)
  delivery = effective_artifacts["delivery_record"]

  {
    playbook: playbook || records.last["playbook"],
    status: next_step == "done" ? "done" : (next_step == "halt" ? "halted" : "in_progress"),
    last_ok_command: last_ok_command,
    current_step: current_step,
    next_step: next_step,
    completed_steps: completed_steps,
    events_total: records.length,
    failed_events: failed_events,
    rollbacks: rollbacks,
    started_at: started_at,
    updated_at: updated_at,
    elapsed_seconds: start_time && end_time ? [(end_time - start_time).round, 0].max : nil,
    triggered_skills: triggered_skills,
    artifacts: effective_artifacts,
    risks: latest_risks,
    latest_verdict: latest_verdict,
    delivery_metadata: delivery.is_a?(Hash) ? validate_delivery_metadata(delivery) : { commit_sha: nil, pr_url: nil },
    last_error: records.last["ok"] == true ? nil : records.last["receipt"]["error"],
    has_valid_event: has_valid_event
  }
end

def build_status_summary(state)
  candidate = state[:artifacts]["candidate"]
  delivery = state[:artifacts]["delivery_record"]
  pending_auths = delivery.is_a?(Hash) && delivery["pending_authorizations"].is_a?(Array) ?
                    deep_copy(delivery["pending_authorizations"]) : []

  {
    playbook: state[:playbook],
    status: state[:status],
    current_step: state[:current_step],
    next_step: state[:next_step],
    completed_steps: state[:completed_steps],
    events_total: state[:events_total],
    failed_events: state[:failed_events],
    rollbacks: state[:rollbacks],
    started_at: state[:started_at],
    updated_at: state[:updated_at],
    elapsed_seconds: state[:elapsed_seconds],
    triggered_skills: state[:triggered_skills],
    candidate_revision: candidate.is_a?(Hash) ? candidate["revision"] : nil,
    latest_verdict: state[:latest_verdict],
    delivery_status: delivery.is_a?(Hash) ? delivery["status"] : nil,
    commit_sha: state[:delivery_metadata][:commit_sha],
    pr_url: state[:delivery_metadata][:pr_url],
    pending_authorizations: pending_auths,
    last_error: state[:last_error]
  }
end

def md_sanitize_inline(value)
  value.to_s.gsub(/\r\n|\r|\n/, " ").gsub("\t", " ").strip
end

def md_escape_cell(value)
  md_sanitize_inline(value).gsub("|", "\\|")
end

def md_code(value, in_table: true)
  text = in_table ? md_escape_cell(value) : md_sanitize_inline(value)
  return "-" if text.empty?

  runs = text.scan(/`+/).map(&:length)
  fence = "`" * ((runs.max || 0) + 1)
  needs_pad = text.start_with?("`") || text.end_with?("`") || text.start_with?(" ") || text.end_with?(" ")
  needs_pad ? "#{fence} #{text} #{fence}" : "#{fence}#{text}#{fence}"
end

def format_elapsed_seconds(seconds)
  return nil unless seconds.is_a?(Integer) && seconds >= 0
  return "#{seconds}s" if seconds < 60

  mins = seconds / 60
  secs = seconds % 60
  format("%dm %02ds (%ds)", mins, secs, seconds)
end

def acceptance_item_passed?(value)
  return true if value == true
  return %w[pass passed ok].include?(value.strip.downcase) if value.is_a?(String)
  return false unless value.is_a?(Hash)

  %w[status verdict result outcome].each do |key|
    next unless value.key?(key)

    item_val = value[key]
    return true if item_val == true
    return %w[pass passed ok].include?(item_val.strip.downcase) if item_val.is_a?(String)
  end
  value["passed"] == true || value["ok"] == true
end

def summarize_acceptance_results(results)
  if results.is_a?(Hash)
    passed = results.values.count { |val| acceptance_item_passed?(val) }
    "#{passed}/#{results.size}"
  elsif results.is_a?(Array)
    passed = results.count { |val| acceptance_item_passed?(val) }
    "#{passed}/#{results.length}"
  end
end

def format_review_overview_line(review)
  executor = md_code(review["executor"], in_table: false)
  details = []
  if review["track"].is_a?(String) && !review["track"].strip.empty?
    details << "track: #{md_code(review['track'], in_table: false)}"
  end
  if review["mode"].is_a?(String) && !review["mode"].strip.empty?
    details << "mode: #{md_code(review['mode'], in_table: false)}"
  end
  if review["methods"].is_a?(Array)
    valid_methods = review["methods"].select { |m| m.is_a?(String) && !m.strip.empty? }
    unless valid_methods.empty?
      methods_text = valid_methods.map { |m| md_code(m, in_table: false) }.join("、")
      details << "methods: #{methods_text}"
    end
  end
  details.empty? ? "- #{executor}" : "- #{executor}（#{details.join('，')}）"
end

def render_status_markdown(summary, verification = nil)
  playbook_val = summary[:playbook].is_a?(String) && !summary[:playbook].strip.empty? ?
                   md_code(summary[:playbook]) : "-"
  status_val = md_code(summary[:status])
  if summary[:status] == "in_progress" && (summary[:current_step] || summary[:next_step])
    cur = summary[:current_step] ? md_code(summary[:current_step]) : "-"
    nxt = summary[:next_step] ? md_code(summary[:next_step]) : "-"
    status_val = "#{status_val}（当前：#{cur}，下一步：#{nxt}）"
  elsif summary[:status] == "halted" && summary[:current_step]
    status_val = "#{status_val}（终止于：#{md_code(summary[:current_step])}）"
  end

  completed_val = if summary[:completed_steps].empty?
                    "无"
                  else
                    summary[:completed_steps].map { |step| md_code(step) }.join(" → ")
                  end

  elapsed_text = format_elapsed_seconds(summary[:elapsed_seconds])
  elapsed_val = elapsed_text ? md_code(elapsed_text) : "-"
  counts_val = "回退 #{summary[:rollbacks]} 次 / 失败 #{summary[:failed_events]} 次（共 #{summary[:events_total]} 条事件）"
  candidate_val = summary[:candidate_revision] ? md_code(summary[:candidate_revision]) : "-"

  verdict_val = summary[:latest_verdict] ? md_code(summary[:latest_verdict]) : "-"
  acceptance_summary = verification.is_a?(Hash) ? summarize_acceptance_results(verification["acceptance_results"]) : nil
  verdict_val = "#{verdict_val}（验收项 #{acceptance_summary} 通过）" if acceptance_summary

  skills_val = if summary[:triggered_skills].empty?
                 "无（单线默认）"
               else
                 summary[:triggered_skills].map { |skill| md_code(skill) }.join("、")
               end

  delivery_val = summary[:delivery_status] ? md_code(summary[:delivery_status]) : "-"
  pending_val = if summary[:pending_authorizations].empty?
                  "无"
                else
                  summary[:pending_authorizations].map do |item|
                    md_code(item.is_a?(String) ? item : JSON.generate(item))
                  end.join("、")
                end

  rows = [
    ["Playbook 路线", playbook_val],
    ["状态", status_val],
    ["已完成阶段", completed_val],
    ["墙钟耗时", elapsed_val],
    ["回退 / 失败", counts_val],
    ["候选指纹", candidate_val],
    ["最新验收结论", verdict_val],
    ["条件 Skill", skills_val],
    ["交付状态", delivery_val]
  ]
  rows << ["本地提交", md_code(summary[:commit_sha])] if summary[:commit_sha]
  rows << ["PR 链接", md_escape_cell(summary[:pr_url])] if summary[:pr_url]
  rows << ["待授权项", pending_val]
  rows << ["错误摘要", md_code(summary[:last_error])] if summary[:last_error]

  lines = [
    "### Stage Playbook 审稿信任摘要",
    "",
    "| 维度 | 摘要 |",
    "| --- | --- |"
  ]
  rows.each { |label, value| lines << "| #{label} | #{value} |" }

  if verification.is_a?(Hash)
    executor = verification["executor"]
    has_executor = executor.is_a?(String) && !executor.strip.empty?
    reviews = verification["reviews"].is_a?(Array) ? verification["reviews"].select { |r| r.is_a?(Hash) } : []
    if has_executor || !reviews.empty?
      lines << ""
      lines << "#### 评审执行概览"
      lines << "- 主验收：#{md_code(executor, in_table: false)}" if has_executor
      reviews.each { |review| lines << format_review_overview_line(review) }
    end
  end

  lines.join("\n")
end

def build_next_input(record_dir, config, options = {})
  has_files = options.key?(:candidate_files) && !options[:candidate_files].empty?
  has_manifest = options.key?(:candidate_manifest)
  check(!(has_files && has_manifest), "--candidate-manifest and --candidate-file cannot be combined")
  check(!options.key?(:base_dir) || has_files, "--base-dir requires --candidate-file for next-input")

  state = replay_record_dir(record_dir, config)
  check(state[:has_valid_event], "no successful stage records found in #{record_dir}")

  if TERMINALS.include?(state[:next_step])
    check(!has_files && !has_manifest,
          "candidate input is only valid when next action finishes a candidate-producing step")
    return {
      playbook: state[:playbook],
      status: state[:status],
      command: nil,
      step: state[:next_step],
      required_artifacts: [],
      missing_artifacts: [],
      artifacts: state[:artifacts],
      risks: state[:risks]
    }
  end

  next_command = state[:last_ok_command] == "enter" ? "finish" : "enter"
  target_step = state[:last_ok_command] == "enter" ? state[:current_step] : state[:next_step]
  step_inputs = playbook_step_inputs(config, state[:playbook], target_step)
  step_output = playbook_step_output(config, state[:playbook], target_step)
  artifacts = state[:artifacts]

  if has_files || has_manifest
    check(next_command == "finish" && step_output == "candidate",
          "candidate input is only valid when next action finishes a candidate-producing step")
    artifacts["candidate"] = if has_files
                               manifest = build_candidate_manifest(options[:candidate_files], options[:base_dir] || CONFIG_DIR)
                               { "revision" => manifest.fetch(:revision), "file_sha256" => manifest.fetch(:file_sha256) }
                             else
                               load_candidate_manifest_json(options[:candidate_manifest])
                             end
  end

  required = next_command == "enter" ? step_inputs.dup : (step_inputs + [step_output])
  missing = required.reject { |key| artifacts[key].is_a?(Hash) }

  {
    playbook: state[:playbook],
    status: state[:status],
    command: next_command,
    step: target_step,
    required_artifacts: required,
    missing_artifacts: missing,
    artifacts: artifacts,
    risks: state[:risks]
  }
end

def execute(config, command, name, step, request, options = {})
  stages = config.fetch("stages")
  playbook = config.fetch("playbooks").fetch(name)
  steps = playbook.fetch("steps")
  index = steps.index(step)
  check(index, "#{name}: unknown step #{step}")
  check(request.is_a?(Hash), "request must be an object")
  artifacts = request.fetch("artifacts")
  check(artifacts.is_a?(Hash), "artifacts must be an object")

  requirements = stages.values.to_h { |stage| [stage.fetch("output"), stage.fetch("required_fields")] }
  requirements["brief"] = ["revision", *playbook.fetch("brief_fields")]
  requirements["candidate"] = ["revision"]
  stage = stages[step]
  # Scenario-specific steps consume the preceding handoff, if any.
  inputs = playbook_step_inputs(config, name, step)
  inputs.each { |input| artifact(artifacts, input, requirements.fetch(input, [])) }
  if artifacts.key?("brief") && inputs.include?("plan_record")
    brief = artifact(artifacts, "brief", requirements.fetch("brief"))
    check(artifacts.fetch("plan_record").fetch("brief_revision") == brief.fetch("revision"),
          "plan_record: stale brief revision")
  end

  output = playbook_step_output(config, name, step)
  candidate_checked = false
  if inputs.include?("candidate")
    verify_candidate_artifact(artifacts.fetch("candidate"), options)
    candidate_checked = true
  end
  if step == "deliver"
    verification = artifact(artifacts, "verification_record", requirements.fetch("verification_record"))
    candidate = artifact(artifacts, "candidate", requirements.fetch("candidate"))
    validate_verification_record(verification, candidate)
    check(verification.fetch("verdict") == "pass",
          "deliver requires verification_record verdict pass")
  end

  if command == "enter"
    check(!options[:verify_candidate] || candidate_checked,
          "--verify-candidate requires a step that consumes or produces candidate")
    risks = request.fetch("risks", [])
    check(risks.is_a?(Array), "risks must be an array")
    triggers = playbook.fetch("triggers", {})
    selected = lambda do |spec|
      condition = spec.fetch("when")
      condition == "always" || (risks & triggers.fetch(condition)).any?
    end
    overrides = request.fetch("skill_bindings", {})
    check(overrides.is_a?(Hash), "request skill_bindings must be an object")
    bindings = config.fetch("skill_bindings", {}).merge(overrides)
    calls = (stage&.fetch("tracks") || []).each_with_object([]) do |track, calls|
      methods = track.fetch("methods", []).select(&selected)
      next unless selected.call(track) || !methods.empty?

      call = resolve_calls([track.reject { |key, _| key == "methods" }], bindings).first
      call["methods"] = resolve_calls(methods, bindings) unless methods.empty?
      calls << call
    end
    response = { step: step, inputs: inputs, output: output, tracks: calls,
                 merge: stage&.fetch("merge"), exit: stage&.fetch("exit") }
    if config.key?("adapter_rules")
      used_namespaces = calls.flat_map do |call|
        [call.fetch("skill"), *call.fetch("methods", []).map { |method| method.fetch("skill") }]
      end.map { |reference| reference.split("/", 2).first }.uniq
      matched_rules = used_namespaces.each_with_object({}) do |namespace, rules|
        list = config["adapter_rules"][namespace]
        rules[namespace] = list if list
      end
      response[:adapter_rules] = matched_rules unless matched_rules.empty?
    end
    return response
  end

  record = artifact(artifacts, output, requirements.fetch(output, []))
  if output == "candidate"
    verify_candidate_artifact(record, options)
    candidate_checked = true
  end
  check(!options[:verify_candidate] || candidate_checked,
        "--verify-candidate requires a step that consumes or produces candidate")
  if step == "plan"
    check(record.fetch("brief_revision") == artifacts.fetch("brief").fetch("revision"),
          "plan_record: stale brief revision")
  elsif step == "verify"
    validate_verification_record(record, artifacts.fetch("candidate"))
    verdict = record.fetch("verdict")
    target = playbook.fetch("on_verify").fetch(verdict) { raise ArgumentError, "unknown verdict: #{verdict}" }
    # A rollback invalidates the target output and every downstream handoff.
    invalidated = if TERMINALS.include?(target) || steps.index(target) > index
                    []
                  else
                    steps.drop(steps.index(target)).map do |affected|
                      playbook_step_output(config, name, affected)
                    end
                  end
    return { step: step, verdict: verdict, next: target, invalidate: invalidated }
  elsif step == "deliver"
    validate_delivery_record(record, artifacts.fetch("candidate"))
  end
  next_step = index + 1 < steps.length ? steps.fetch(index + 1) : "done"
  { step: step, next: next_step, invalidate: [] }
end

begin
  config = YAML.safe_load(File.read(CONFIG_PATH))
  validate_config(config)
  positional, options = parse_args(ARGV)
  command = positional.first
  allowed = COMMAND_ALLOWED_OPTIONS[command]
  check(allowed && (options.keys - allowed).empty?, USAGE)
  output_text = nil
  result = case command
           when "validate"
             check(positional.length == 1, USAGE)
             { playbooks: config.fetch("playbooks").keys }
           when "validate-skills"
             check(positional.length == 1, USAGE)
             tracks = config.fetch("stages").values.flat_map { |stage| stage.fetch("tracks") }
             specs = tracks.flat_map { |track| skill_specs(track) }
             calls = resolve_calls(specs.uniq { |spec| spec.fetch("skill") },
                                   config.fetch("skill_bindings", {}))
             { skills: calls.to_h { |call| [call.fetch("skill"), call.fetch("invocation").fetch("path")] } }
           when "status"
             check(positional.length == 1 && options.key?(:record_dir), USAGE)
             format_name = options.fetch(:format, "json")
             check(STATUS_FORMATS.include?(format_name),
                   "invalid --format: #{format_name} (expected json or markdown)")
             state = replay_record_dir(options[:record_dir], config)
             summary = build_status_summary(state)
             if format_name == "markdown"
               output_text = render_status_markdown(summary, state[:artifacts]["verification_record"])
               nil
             else
               summary
             end
           when "next-input"
             check(positional.length == 1 && options.key?(:record_dir), USAGE)
             build_next_input(options[:record_dir], config, options)
           when "candidate-manifest"
             build_candidate_manifest(positional.drop(1), options[:base_dir] || CONFIG_DIR)
           when "enter", "finish"
             check(positional.length == 3, USAGE)
             check(!options.key?(:base_dir) || options[:verify_candidate],
                   "--base-dir requires --verify-candidate for enter and finish")
             name, step = positional[1], positional[2]
             raw_input = $stdin.read
             request_parsed = false
             request_value = nil
             begin
               request_value = JSON.parse(raw_input)
               request_parsed = true
               step_result = execute(config, command, name, step, request_value, options)
               if options[:record_dir]
                 record_stage_event(options[:record_dir], command, name, step,
                                    request_parsed, request_value, raw_input, { ok: true }.merge(step_result))
               end
               step_result
             rescue ArgumentError, KeyError, TypeError, SystemCallError, JSON::ParserError => error
               if options[:record_dir]
                 begin
                   record_stage_event(options[:record_dir], command, name, step,
                                      request_parsed, request_value, raw_input, { ok: false, error: error.message })
                 rescue SystemCallError
                   # Preserve the original stage error if recording itself also fails.
                 end
               end
               raise
             end
           else
             raise ArgumentError, USAGE
           end
  if output_text
    puts output_text
  else
    puts JSON.generate({ ok: true }.merge(result))
  end
rescue ArgumentError, KeyError, TypeError, SystemCallError, JSON::ParserError, Psych::Exception => error
  warn JSON.generate(ok: false, error: error.message)
  exit 1
end
