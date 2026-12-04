// SPDX-License-Identifier: MIT
pragma solidity 0.8.26;

abstract contract WriterOnly {
    address public immutable writer;
    constructor(address authorizedWriter) {
        require(authorizedWriter != address(0), "zero writer");
        writer = authorizedWriter;
    }
    modifier onlyWriter() {
        require(msg.sender == writer, "unauthorized writer");
        _;
    }
}

contract AuditAnchor is WriterOnly {
    struct Entry { bytes32 digest; uint256 firstSeq; uint256 lastSeq; bool exists; }
    mapping(bytes32 => Entry) private entries;
    uint256 public lastAnchoredSeq;
    event Anchored(bytes32 indexed batchId, bytes32 digest, uint256 firstSeq, uint256 lastSeq);
    constructor(address authorizedWriter) WriterOnly(authorizedWriter) {}
    function anchor(bytes32 batchId, bytes32 digest, uint256 firstSeq, uint256 lastSeq)
        external onlyWriter
    {
        require(batchId != bytes32(0) && digest != bytes32(0), "zero digest/id");
        require(!entries[batchId].exists, "duplicate");
        require(firstSeq == lastAnchoredSeq + 1 && lastSeq >= firstSeq, "invalid range");
        entries[batchId] = Entry(digest, firstSeq, lastSeq, true);
        lastAnchoredSeq = lastSeq;
        emit Anchored(batchId, digest, firstSeq, lastSeq);
    }
    function get(bytes32 batchId) external view returns (bytes32, uint256, uint256, bool) {
        Entry memory e = entries[batchId];
        return (e.digest, e.firstSeq, e.lastSeq, e.exists);
    }
}

contract ApprovalReceipt is WriterOnly {
    struct Entry { bytes32 digest; uint8 kind; bool exists; }
    mapping(bytes32 => Entry) private entries;
    event Receipted(bytes32 indexed receiptId, bytes32 digest, uint8 kind);
    constructor(address authorizedWriter) WriterOnly(authorizedWriter) {}
    function record(bytes32 receiptId, bytes32 digest, uint8 kind) external onlyWriter {
        require(receiptId != bytes32(0) && digest != bytes32(0), "zero digest/id");
        require(!entries[receiptId].exists, "duplicate");
        require(kind >= 1 && kind <= 5, "invalid kind");
        entries[receiptId] = Entry(digest, kind, true);
        emit Receipted(receiptId, digest, kind);
    }
    function get(bytes32 receiptId) external view returns (bytes32, uint8, bool) {
        Entry memory e = entries[receiptId];
        return (e.digest, e.kind, e.exists);
    }
}

contract ModelRegistry is WriterOnly {
    struct Entry {
        bytes32 artifactDigest; uint8 family; uint32 version;
        bytes32 metricsDigest; bytes32 promotionReceiptId; bool exists;
    }
    mapping(bytes32 => Entry) private entries;
    mapping(uint8 => mapping(uint32 => bool)) private versions;
    ApprovalReceipt public immutable receipts;
    event Registered(bytes32 indexed modelId, bytes32 artifactDigest, uint8 family, uint32 version);
    constructor(address authorizedWriter, address receiptContract) WriterOnly(authorizedWriter) {
        require(receiptContract.code.length > 0, "missing receipts");
        receipts = ApprovalReceipt(receiptContract);
        require(receipts.writer() == authorizedWriter, "wrong receipt writer");
    }
    function register(
        bytes32 modelId, bytes32 artifactDigest, uint8 family, uint32 version,
        bytes32 metricsDigest, bytes32 promotionReceiptId
    ) external onlyWriter {
        require(modelId != bytes32(0) && artifactDigest != bytes32(0)
            && metricsDigest != bytes32(0), "zero digest/id");
        require(family >= 1 && family <= 2 && version > 0, "invalid version");
        require(!entries[modelId].exists && !versions[family][version], "duplicate");
        (, uint8 kind, bool exists) = receipts.get(promotionReceiptId);
        require(exists && kind == 5, "missing promotion receipt");
        entries[modelId] = Entry(
            artifactDigest, family, version, metricsDigest, promotionReceiptId, true
        );
        versions[family][version] = true;
        emit Registered(modelId, artifactDigest, family, version);
    }
    function get(bytes32 modelId) external view returns (
        bytes32, uint8, uint32, bytes32, bytes32, bool
    ) {
        Entry memory e = entries[modelId];
        return (e.artifactDigest, e.family, e.version, e.metricsDigest,
            e.promotionReceiptId, e.exists);
    }
}
